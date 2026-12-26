// SPDX-License-Identifier: GPL-3.0-or-later
//! Model visibilities from model images, and the model column of a
//! Measurement Set (task G6, `research/g6-predict.md`).
//!
//! Copyright (C) 2026 Gijs Molenaar. Licensed under the GNU General Public
//! License, version 3 or (at your option) any later version; see `LICENSE`.
//!
//! As WSClean 3.7 does after a clean and with `-predict`: the model images
//! (`<name>-model.fits`, or `<name>-000k-model.fits` per output channel) are
//! predicted with the gridder's `dirty2vis`, without weights or mask, at the
//! Measurement Set's own channel frequencies, into every selected row (the
//! field and data description, cross-correlations; flags play no part).
//! Under `-pol I` on linear feeds the model column gets `XX = YY = I` and
//! `XY = YX = 0`. Channels outside `-channel-range` keep their values, as do
//! rows outside the selection; a column added here starts at zero in every
//! row (WSClean's `FillModelColumn`), laid out as W1's `ensure_column` lays
//! it out (TiledShapeStMan, DATA's comment).
//!
//! The selected rows are predicted in fixed blocks ([`block_rows`]), so that
//! the binary and `snel image` (through the extension) give the same
//! bits: the gridder's plan depends on the rows of a call.

use super::fits;
use super::input::{self, Selection};
use super::spectral;
use crate::ms::{DataType, Table};
use crate::ms_pending::ModelMarks;
use crate::ms_write::boundary;
use crate::ms_write::{NewColumn, NewManager, TableWriter};
use crate::wgridder::{self, Options, Real};
use rayon::prelude::*;
use rustfft::num_complex::Complex;
use std::path::{Path, PathBuf};
use std::time::Instant;

/// Cells (rows × channels) predicted per gridder call.
pub const BLOCK_CELLS: usize = 1 << 27;
/// Bytes of complex64 cells per written chunk (W1's `CHUNK_BYTES`).
pub const CHUNK_BYTES: usize = 64 << 20;
/// Bytes per tile of an added column (W1's `TILE_BYTES`).
pub const TILE_BYTES: usize = 1 << 20;

/// Selected rows per gridder call for `nchan` channels.
pub fn block_rows(nchan: usize) -> usize {
    (BLOCK_CELLS / nchan.max(1)).max(1)
}

/// Rows per written chunk: about [`CHUNK_BYTES`] of complex64 cells, a
/// multiple of 64 rows (W1's `chunk_rows_for`).
pub fn chunk_rows(cells_per_row: usize) -> usize {
    let rows = CHUNK_BYTES / (cells_per_row.max(1) * 8);
    (rows / 64 * 64).max(64)
}

/// The model image files WSClean's `-predict` reads.
pub fn model_paths(name: &str, channels_out: usize) -> Vec<PathBuf> {
    if channels_out <= 1 {
        vec![PathBuf::from(format!("{name}-model.fits"))]
    } else {
        (0..channels_out)
            .map(|k| PathBuf::from(format!("{name}-{k:04}-model.fits")))
            .collect()
    }
}

/// One model image in the gridder's layout (`pixels[x * n + y]`).
#[derive(Clone, Debug)]
pub struct ModelImage {
    pub path: PathBuf,
    pub n: usize,
    /// Pixel size in radians (`CDELT2`).
    pub scale: f64,
    /// `CRVAL1`, `CRVAL2` in radians.
    pub centre: (f64, f64),
    /// `CRVAL3` in Hz when the third axis is frequency.
    pub frequency: Option<f64>,
    pub pixels: Vec<f64>,
}

fn card<'a>(cards: &'a fits::RawCards, key: &str) -> Option<&'a str> {
    cards
        .iter()
        .find(|(k, _)| k == key)
        .map(|(_, v)| v.as_str())
}

fn float(cards: &fits::RawCards, key: &str, path: &Path) -> Result<f64, String> {
    let text = card(cards, key).ok_or_else(|| format!("{}: no {key}", path.display()))?;
    text.trim()
        .replace(['D', 'd'], "E")
        .parse::<f64>()
        .map_err(|_| format!("{}: {key} = {text:?} is not a number", path.display()))
}

fn freq_axis_hz(cards: &fits::RawCards, path: &Path) -> Result<Option<f64>, String> {
    if !card(cards, "CTYPE3")
        .map(str::trim)
        .is_some_and(|t| t.to_ascii_uppercase().starts_with("FREQ"))
    {
        return Ok(None);
    }
    let Ok(crval) = float(cards, "CRVAL3", path) else {
        return Ok(None);
    };
    let unit = card(cards, "CUNIT3").map(str::trim).unwrap_or("");
    let scale = match unit.to_ascii_lowercase().as_str() {
        "" | "hz" => 1.0,
        "khz" => 1e3,
        "mhz" => 1e6,
        "ghz" => 1e9,
        "thz" => 1e12,
        _ => {
            return Err(format!(
                "{}: CUNIT3 = {unit:?} is not a frequency unit",
                path.display()
            ));
        }
    };
    let crpix = if card(cards, "CRPIX3").is_some() {
        float(cards, "CRPIX3", path)?
    } else {
        1.0
    };
    let cdelt = if card(cards, "CDELT3").is_some() {
        float(cards, "CDELT3", path)?
    } else {
        0.0
    };
    let offset = if crpix == 1.0 {
        0.0
    } else {
        (1.0 - crpix) * cdelt
    };
    let value = if offset == 0.0 { crval } else { crval + offset };
    Ok(Some(if scale == 1.0 { value } else { value * scale }))
}

/// Read a model image written by gemclean or WSClean (a square SIN image of
/// one frequency and one Stokes plane, BITPIX −32 or −64).
pub fn read_model(path: &Path) -> Result<ModelImage, String> {
    let (cards, data) = fits::read(path)?;
    let n = float(&cards, "NAXIS1", path)? as usize;
    if float(&cards, "NAXIS2", path)? as usize != n || n < 2 {
        return Err(format!(
            "{}: the model image must be square",
            path.display()
        ));
    }
    for axis in ["NAXIS3", "NAXIS4"] {
        if card(&cards, axis).is_some() && float(&cards, axis, path)? != 1.0 {
            return Err(format!(
                "{}: {axis} must be 1 (one frequency and one Stokes plane)",
                path.display()
            ));
        }
    }
    for (key, want) in [("CTYPE1", "RA---SIN"), ("CTYPE2", "DEC--SIN")] {
        if card(&cards, key).map(str::trim) != Some(want) {
            return Err(format!("{}: {key} must be {want}", path.display()));
        }
    }
    for (key, want) in [("BSCALE", 1.0), ("BZERO", 0.0)] {
        if card(&cards, key).is_some() && float(&cards, key, path)? != want {
            return Err(format!("{}: {key} must be {want}", path.display()));
        }
    }
    let cdelt1 = float(&cards, "CDELT1", path)?;
    let cdelt2 = float(&cards, "CDELT2", path)?;
    if cdelt2.is_nan() || cdelt2 <= 0.0 || ((cdelt1 + cdelt2) / cdelt2).abs() > 1e-12 {
        return Err(format!(
            "{}: CDELT1 = {cdelt1}, CDELT2 = {cdelt2}: square pixels with RA \
             increasing to the left are needed",
            path.display()
        ));
    }
    let centre = (n / 2 + 1) as f64;
    for key in ["CRPIX1", "CRPIX2"] {
        if float(&cards, key, path)? != centre {
            return Err(format!(
                "{}: {key} must be {centre} (the phase centre at pixel n/2)",
                path.display()
            ));
        }
    }
    let ra = float(&cards, "CRVAL1", path)?.to_radians();
    let dec = float(&cards, "CRVAL2", path)?.to_radians();
    if data.len() != n * n {
        return Err(format!(
            "{}: {} pixels, not {n}²",
            path.display(),
            data.len()
        ));
    }
    let frequency = freq_axis_hz(&cards, path)?;
    // `fits::gridder_to_fits` is a transpose, its own inverse.
    let pixels = fits::gridder_to_fits(n, &data);
    Ok(ModelImage {
        path: path.to_path_buf(),
        n,
        scale: cdelt2.to_radians(),
        centre: (ra, dec),
        frequency,
        pixels,
    })
}

pub(crate) fn angle_gap(a: f64, b: f64) -> f64 {
    let d = (a - b).rem_euclid(std::f64::consts::TAU);
    d.min(std::f64::consts::TAU - d)
}

/// The output channel of each channel of the MS (in its order), as the
/// imaging groups them: `-channel-range` on the channels in ascending
/// frequency, then `-average-channels`, then the `-channels-out` groups of
/// the averaged channels; None outside the range.
pub fn channel_map(
    freq: &[f64],
    range: Option<(usize, usize)>,
    average: usize,
    channels_out: usize,
) -> Result<Vec<Option<usize>>, String> {
    let keep = spectral::channel_groups(freq, range, 1)?.remove(0);
    let a = average.max(1);
    let averaged: Vec<&[usize]> = keep.chunks(a).collect();
    let mean: Vec<f64> = averaged
        .iter()
        .map(|g| g.iter().map(|&c| freq[c]).sum::<f64>() / g.len() as f64)
        .collect();
    let groups = spectral::channel_groups(&mean, None, channels_out)?;
    let mut out = vec![None; freq.len()];
    for (k, group) in groups.iter().enumerate() {
        for &j in group {
            for &c in averaged[j] {
                out[c] = Some(k);
            }
        }
    }
    Ok(out)
}

/// Read `name`'s model images, in output-channel order.
pub fn read_models(name: &str, channels_out: usize) -> Result<Vec<ModelImage>, String> {
    model_paths(name, channels_out)
        .iter()
        .map(|p| read_model(p))
        .collect()
}

/// Model images and how the channels of the MS map onto them.
#[derive(Clone, Debug)]
pub struct Predictor {
    pub models: Vec<ModelImage>,
    /// Output channel of each channel of the MS (None: not predicted).
    pub map: Vec<Option<usize>>,
    pub opts: Options,
    pub single: bool,
}

/// Reused across blocks of one prediction. Only the working precision is
/// populated. The gridder plan itself depends on the UVW of each block.
#[derive(Default)]
pub struct PredictBuffers {
    single: Scratch<f32>,
    double: Scratch<f64>,
}

#[derive(Default)]
struct Scratch<T> {
    image: Vec<T>,
    vis: Vec<Complex<T>>,
}

impl Predictor {
    /// `models` in output-channel order; the gridder's options are those of
    /// gemclean's measurement (`flip_v`, `flip_w`, accuracy, w-term).
    pub fn new(
        models: Vec<ModelImage>,
        map: Vec<Option<usize>>,
        epsilon: f64,
        wgridding: bool,
        single: bool,
    ) -> Result<Predictor, String> {
        let first = models.first().ok_or("no model image")?;
        for m in &models[1..] {
            if m.n != first.n
                || m.scale != first.scale
                || angle_gap(m.centre.0, first.centre.0) > 1e-9
                || (m.centre.1 - first.centre.1).abs() > 1e-9
            {
                return Err(format!(
                    "{} and {} differ in size, scale or centre",
                    first.path.display(),
                    m.path.display()
                ));
            }
        }
        let used = map.iter().flatten().copied().max().map_or(0, |k| k + 1);
        if used != models.len() {
            return Err(format!(
                "{} model images for {used} output channels",
                models.len()
            ));
        }
        let opts = Options {
            nx: first.n,
            ny: first.n,
            pixsize_x: first.scale,
            pixsize_y: first.scale,
            epsilon,
            do_wgridding: wgridding,
            flip_v: true,
            flip_w: true,
            ..Options::default()
        };
        Ok(Predictor {
            models,
            map,
            opts,
            single,
        })
    }

    /// Read `name`'s model images and map the channels `freq` onto them.
    #[allow(clippy::too_many_arguments)]
    pub fn from_files(
        name: &str,
        freq: &[f64],
        channels_out: usize,
        range: Option<(usize, usize)>,
        average: usize,
        epsilon: f64,
        wgridding: bool,
        single: bool,
    ) -> Result<Predictor, String> {
        let models = read_models(name, channels_out)?;
        Predictor::for_channels(
            models,
            freq,
            channels_out,
            range,
            average,
            epsilon,
            wgridding,
            single,
        )
    }

    /// Map the channels `freq` onto the model images `models`.
    #[allow(clippy::too_many_arguments)]
    pub fn for_channels(
        models: Vec<ModelImage>,
        freq: &[f64],
        channels_out: usize,
        range: Option<(usize, usize)>,
        average: usize,
        epsilon: f64,
        wgridding: bool,
        single: bool,
    ) -> Result<Predictor, String> {
        let map = channel_map(freq, range, average, channels_out)?;
        Predictor::new(models, map, epsilon, wgridding, single)
    }

    /// Refuse a model whose centre is not the field's phase centre.
    pub fn check_centre(&self, phase_dir: (f64, f64)) -> Result<(), String> {
        let m = &self.models[0];
        if angle_gap(m.centre.0, phase_dir.0) > 1e-9 || (m.centre.1 - phase_dir.1).abs() > 1e-9 {
            return Err(format!(
                "{}: the image centre ({:.9}, {:.9}) deg is not the field's phase centre \
                 ({:.9}, {:.9}) deg; a shifted model is not supported",
                m.path.display(),
                m.centre.0.to_degrees(),
                m.centre.1.to_degrees(),
                phase_dir.0.to_degrees(),
                phase_dir.1.to_degrees()
            ));
        }
        Ok(())
    }

    /// Refuse options no data could make acceptable, and an image size that
    /// is not the models' (the fields are public).
    pub fn check_options(&self) -> Result<(), String> {
        let (nx, ny) = (self.opts.nx, self.opts.ny);
        for m in &self.models {
            if (nx, ny) != (m.n, m.n) || m.pixels.len() != m.n * m.n {
                return Err(format!(
                    "{}: {} pixels of a {} x {} model, predicted as {nx} x {ny}",
                    m.path.display(),
                    m.pixels.len(),
                    m.n,
                    m.n
                ));
            }
        }
        if self.single {
            wgridder::check_options::<f32>(&self.opts)
        } else {
            wgridder::check_options::<f64>(&self.opts)
        }
    }

    /// Refuse what [`Self::predict`] of these rows and channels would refuse,
    /// without predicting: it makes the same plans. A writer checks every
    /// block before it changes its table.
    pub fn check(&self, uvw: &[f64], freq: &[f64]) -> Result<(), String> {
        self.check_options()?;
        self.check_channels(freq)?;
        if !uvw.len().is_multiple_of(3) {
            return Err("uvw must be rows × 3".into());
        }
        if uvw.is_empty() {
            return Ok(());
        }
        for (_, _, f) in self.passes(freq) {
            if self.single {
                wgridder::plan::<f32>(&self.opts, uvw, &f, None, None, None)?;
            } else {
                wgridder::plan::<f64>(&self.opts, uvw, &f, None, None, None)?;
            }
        }
        Ok(())
    }

    fn check_channels(&self, freq: &[f64]) -> Result<(), String> {
        if freq.len() != self.map.len() {
            return Err(format!(
                "{} channels given, the channel map has {}",
                freq.len(),
                self.map.len()
            ));
        }
        Ok(())
    }

    /// The gridder passes of a prediction: each model with a nonzero pixel
    /// and a channel, its channels and their frequencies.
    fn passes<'a>(
        &'a self,
        freq: &'a [f64],
    ) -> impl Iterator<Item = (&'a ModelImage, Vec<usize>, Vec<f64>)> {
        self.models.iter().enumerate().filter_map(|(k, model)| {
            let chans: Vec<usize> = (0..freq.len())
                .filter(|&c| self.map[c] == Some(k))
                .collect();
            if chans.is_empty() || model.pixels.iter().all(|&p| p == 0.0) {
                return None;
            }
            let f = chans.iter().map(|&c| freq[c]).collect();
            Some((model, chans, f))
        })
    }

    /// Stokes I model visibilities of the rows `uvw` (metres, 3 per row) at
    /// the MS's channels `freq`: `rows × nchan`, zero in channels without a
    /// model.
    pub fn predict(&self, uvw: &[f64], freq: &[f64]) -> Result<Vec<Complex<f32>>, String> {
        let mut out = vec![Complex::default(); uvw.len() / 3 * freq.len()];
        self.predict_into(uvw, freq, &mut out, &mut PredictBuffers::default())?;
        Ok(out)
    }

    /// Storage for the model pixels, converted plane and largest gridder
    /// visibility buffer. The caller accounts for its own output blocks.
    pub fn buffer_bytes(&self, rows: usize) -> usize {
        let mut widths = vec![0usize; self.models.len()];
        for &k in self.map.iter().flatten() {
            widths[k] += 1;
        }
        let width = widths.into_iter().max().unwrap_or(0);
        let pixels = self.models[0].pixels.len();
        let real = if self.single { 4 } else { 8 };
        self.models.len() * pixels * 8 + (pixels + 2 * rows * width) * real
    }

    /// As [`Self::predict`], writing directly into a caller-owned block.
    pub fn predict_into(
        &self,
        uvw: &[f64],
        freq: &[f64],
        out: &mut [Complex<f32>],
        buffers: &mut PredictBuffers,
    ) -> Result<(), String> {
        self.check_options()?;
        if !uvw.len().is_multiple_of(3) || out.len() != uvw.len() / 3 * freq.len() {
            return Err("uvw must be rows × 3 and out rows × nchan".into());
        }
        if self.single {
            self.predict_in(uvw, freq, out, &mut buffers.single)
        } else {
            self.predict_in(uvw, freq, out, &mut buffers.double)
        }
    }

    fn predict_in<T: Real + Send + Sync>(
        &self,
        uvw: &[f64],
        freq: &[f64],
        out: &mut [Complex<f32>],
        scratch: &mut Scratch<T>,
    ) -> Result<(), String> {
        self.check_channels(freq)?;
        let rows = uvw.len() / 3;
        let nchan = freq.len();
        out.fill(Complex::default());
        if rows == 0 {
            return Ok(());
        }
        let Scratch { image, vis } = scratch;
        for (model, chans, f) in self.passes(freq) {
            model
                .pixels
                .par_iter()
                .map(|&p| T::of(p))
                .collect_into_vec(image);
            let m = chans.len();
            // Unequal channel groups must not double the retained allocation.
            // dirty2vis clears every element, including inactive cells.
            let len = rows * m;
            if vis.len() < len {
                vis.reserve_exact(len - vis.len());
                vis.resize(len, Complex::default());
            }
            let vis = &mut vis[..len];
            wgridder::dirty2vis(&self.opts, uvw, &f, image, None, None, vis)?;
            out.par_chunks_mut(nchan)
                .zip(vis.par_chunks(m))
                .for_each(|(o, v)| {
                    for (j, &c) in chans.iter().enumerate() {
                        o[c] = Complex::new(v[j].re.to() as f32, v[j].im.to() as f32);
                    }
                });
        }
        Ok(())
    }
}

/// What [`write_model_column`] did.
#[derive(Clone, Debug)]
pub struct Written {
    pub column: String,
    pub added: bool,
    pub rows_selected: u64,
    pub rows_total: u64,
    pub channels_predicted: usize,
    pub blocks: usize,
    pub begin_seconds: f64,
    pub mark_seconds: f64,
    pub sync_seconds: f64,
    pub finish_seconds: f64,
}

#[cfg(test)]
fn complex_bytes(v: &[Complex<f32>]) -> Vec<u8> {
    let mut out = Vec::with_capacity(v.len() * 8);
    for c in v {
        out.extend_from_slice(&c.re.to_ne_bytes());
        out.extend_from_slice(&c.im.to_ne_bytes());
    }
    out
}

#[cfg(test)]
fn complex_of(bytes: &[u8]) -> Vec<Complex<f32>> {
    bytes
        .as_chunks::<8>()
        .0
        .iter()
        .map(|b| {
            Complex::new(
                f32::from_ne_bytes(b[..4].try_into().unwrap()),
                f32::from_ne_bytes(b[4..].try_into().unwrap()),
            )
        })
        .collect()
}

fn ms_err(e: crate::ms::MsError) -> String {
    e.to_string()
}

/// Refuse an MS whose column `name` cannot take the model, changing nothing.
/// Returns None for a column that is there, with every cell the prediction
/// writes or reads first checked, else the column to add: DATA's comment and
/// cell shape (then every row is written, zero outside the selection).
fn check_column(
    w: &mut TableWriter,
    name: &str,
    target: &Target,
    initialize: bool,
) -> Result<Option<NewColumn>, String> {
    if name == "DATA" {
        return Err("DATA is never written".into());
    }
    let (ncorr, nchan) = (target.band.correlations.len(), target.band.freq.len());
    let cell = ncorr * nchan;
    let shape = vec![ncorr as i64, nchan as i64];
    w.check_close().map_err(ms_err)?;
    if let Ok(index) = w.dat.column(name) {
        let desc = &w.dat.columns[index];
        if desc.dtype != DataType::Complex.code() || !desc.is_array() {
            return Err(format!("{name} exists but is not a complex array column"));
        }
        // A variable cell may be resized by an unread full put. The manager
        // checks each step below, including the shape of any bytes we keep.
        let fixed = w.dat.bindings[index]
            .shape
            .as_ref()
            .and_then(Option::as_deref)
            .or(desc.shape.as_deref())
            .unwrap_or_default();
        let wrong_shape =
            (desc.ndim > 0 && desc.ndim != 2) || (!fixed.is_empty() && fixed != shape);
        let fixed = !fixed.is_empty();
        let first = w.read_model_storage(name, 0, 1).map_err(|e| {
            format!("{name}: row 0 cannot be read ({e}); remove the column or write it first")
        })?;
        if first.bytes.len() != cell * 8 || wrong_shape || (fixed && first.shape != shape) {
            return Err(format!(
                "{name}: row 0 is not a cell of {ncorr} correlations × {nchan} channels; \
                 WSClean would reset it, gemclean refuses (research/g6-predict.md)"
            ));
        }
        target.for_each_span(initialize, |range, block| {
            for s in target.steps(range, block, initialize) {
                w.check_put(name, s.at, s.count, &shape, s.read)
                    .map_err(|e| {
                        format!("{e}; the model has {ncorr} correlations × {nchan} channels")
                    })?;
            }
            Ok(())
        })?;
        w.check_room(name, &target.rows).map_err(ms_err)?;
        return Ok(None);
    }
    let data = w.dat.column("DATA").map_err(ms_err)?;
    let comment = w.dat.columns[data].comment.clone();
    let manager = if name == "MODEL_DATA" {
        "TiledModel".to_string()
    } else {
        "Tiled".to_string()
            + &name
                .to_lowercase()
                .split('_')
                .map(|p| {
                    let mut c = p.chars();
                    c.next().map_or(String::new(), |f| {
                        f.to_uppercase().collect::<String>() + c.as_str()
                    })
                })
                .collect::<String>()
    };
    let tile_rows = (TILE_BYTES / (cell * 8)).max(1);
    let new = NewColumn {
        name: name.to_string(),
        dtype: DataType::Complex.code(),
        array: true,
        ndim: 2,
        shape,
        option: 4,
        max_length: 0,
        comment,
        dm_type: "TiledShapeStMan".into(),
        dm_group: manager.clone(),
        default: Vec::new(),
        manager: NewManager::TiledShape {
            name: manager,
            tile: vec![ncorr as i64, nchan as i64, tile_rows as i64],
        },
    };
    w.check_add_column(&new)
        .map_err(|e| format!("{name} cannot be added: {e}"))?;
    Ok(Some(new))
}

/// Predict `pred`'s model into column `column` of `ms` for the rows `sel`
/// takes, through the core writer (`TableWriter`), flushing every chunk.
///
/// In a chunk of an existing column whose selected rows are consecutive,
/// when every channel has a model image, only those rows are written and
/// nothing is read first (issue #481, as `core_model.write_model_data`:
/// each of their cells is overwritten, the chunk's other rows are not
/// touched); any other chunk is read, changed and written whole.
pub fn write_model_column(
    ms: &Path,
    sel: &Selection,
    column: &str,
    pred: &Predictor,
) -> Result<Written, String> {
    write_model_column_with(ms, sel, column, pred, &Layout::default()).map(|(w, _)| w)
}

/// The chunks and blocks of [`write_model_column`]; the defaults are the
/// binary's, the rest is for the identity test.
#[derive(Clone, Copy, Debug, Default)]
struct Layout {
    /// Rows per written chunk (None: [`chunk_rows`]).
    chunk_rows: Option<u64>,
    /// Selected rows per gridder call (None: [`block_rows`]).
    block_rows: Option<usize>,
    /// Read every chunk of an existing column before writing it whole, as
    /// before issue #481 (the identity test's reference).
    read_first: bool,
}

/// What a checked prediction writes, and where.
struct Target {
    band: input::Band,
    /// The parallel hands.
    hands: (usize, usize),
    rows: Vec<u64>,
    per_chunk: u64,
    per_block: usize,
    /// Whether a run of rows of a column that is there is written unread:
    /// only when all of each cell is written.
    unread: bool,
}

/// One put of the model column: rows `at..at + count`, of which the block's
/// selected rows `first..end` get the model; `read` first when the others
/// or some channels keep their values.
struct Step {
    at: u64,
    count: u64,
    first: usize,
    end: usize,
    read: bool,
}

/// The rows from a block's first to its last selected row.
fn span(block: &[u64]) -> (u64, u64) {
    (block[0], *block.last().unwrap() + 1)
}

impl Target {
    /// Preflight and execution use identical block boundaries. A retry
    /// after column creation must also check the zero-filled gaps.
    fn for_each_span(
        &self,
        initialize: bool,
        mut visit: impl FnMut((u64, u64), &[u64]) -> Result<(), String>,
    ) -> Result<(), String> {
        let mut cursor = 0;
        for block in self.rows.chunks(self.per_block) {
            let (lo, hi) = span(block);
            if initialize && cursor < lo {
                visit((cursor, lo), &[])?;
            }
            visit((lo, hi), block)?;
            cursor = hi;
        }
        if initialize && cursor < self.band.rows_total {
            visit((cursor, self.band.rows_total), &[])?;
        }
        Ok(())
    }

    /// The puts that write rows `from..to`, chunk by chunk, with the selected
    /// rows `block`; every row of a column `added` by this prediction.
    fn steps(&self, (from, to): (u64, u64), block: &[u64], added: bool) -> Vec<Step> {
        let mut steps = Vec::new();
        let mut first = block.partition_point(|&r| r < from);
        let mut start = from;
        while start < to {
            let n = self.per_chunk.min(to - start);
            // The chunk's selected rows are `block[first..end]`.
            let end = first + block[first..].partition_point(|&r| r < start + n);
            // One run of rows, every cell of it written: nothing to keep,
            // and the chunk's other rows stay as they are (issue #481).
            let run = !added
                && self.unread
                && end > first
                && block[end - 1] - block[first] == (end - first - 1) as u64;
            // Nothing to change in a chunk without selected rows.
            if added || end > first {
                steps.push(Step {
                    at: if run { block[first] } else { start },
                    count: if run { (end - first) as u64 } else { n },
                    first,
                    end,
                    read: !added && !run,
                });
            }
            first = end;
            start += n;
        }
        steps
    }
}

/// What [`check_model_column`] found, for [`write_checked_column`]: the rows
/// as runs `(first, count)`, few next to the rows.
pub struct Checked {
    sel: Selection,
    runs: Vec<(u64, u64)>,
}

/// Refuse, changing nothing, what [`write_model_column`] with the same
/// arguments would refuse, by the same checks. With several tables, check them all before writing the
/// first (issue #669).
pub fn check_model_column(
    ms: &Path,
    sel: &Selection,
    column: &str,
    pred: &Predictor,
) -> Result<Checked, String> {
    let (w, plan) = prepare_single(ms, sel, column, pred, &Layout::default())?;
    w.discard().map_err(ms_err)?;
    let mut runs: Vec<(u64, u64)> = Vec::new();
    for r in plan.target.rows {
        match runs.last_mut() {
            Some((first, n)) if *first + *n == r => *n += 1,
            _ => runs.push((r, 1)),
        }
    }
    Ok(Checked {
        sel: sel.clone(),
        runs,
    })
}

/// Check the same selection under the write lock before publishing a mark.
pub fn write_checked_column(
    ms: &Path,
    column: &str,
    pred: &Predictor,
    checked: Checked,
) -> Result<Written, String> {
    let (w, plan) = prepare_single(ms, &checked.sel, column, pred, &Layout::default())?;
    let rows = checked.runs.iter().flat_map(|&(r, n)| r..r + n);
    if plan.target.rows.iter().copied().ne(rows) {
        return Err("model selection changed before write".into());
    }
    write_single(w, plan, pred, false).map(|(written, _)| written)
}

/// [`write_model_column`] with its layout given; also returns the first row
/// of every chunk of the model column that was read.
fn write_model_column_with(
    ms: &Path,
    sel: &Selection,
    column: &str,
    pred: &Predictor,
    layout: &Layout,
) -> Result<(Written, Vec<u64>), String> {
    let (w, plan) = prepare_single(ms, sel, column, pred, layout)?;
    write_single(w, plan, pred, false)
}

fn prepare_single(
    ms: &Path,
    sel: &Selection,
    column: &str,
    pred: &Predictor,
    layout: &Layout,
) -> Result<(TableWriter, Plan), String> {
    let band = input::band(ms, sel)?;
    let mut w = open_target(ms)?;
    let plan = Plan::prepare(
        &mut w,
        band,
        sel,
        column,
        pred,
        layout,
        &attempt_id(),
        &format!(
            "gemclean -predict -field {} -model-column {column} {} (with original model images and options)",
            sel.field,
            ms.display()
        ),
    )?;
    Ok((w, plan))
}

fn write_single(
    mut w: TableWriter,
    mut plan: Plan,
    pred: &Predictor,
    python: bool,
) -> Result<(Written, Vec<u64>), String> {
    plan.begin(&mut w)?;
    let (mut written, reads) = plan.write(&mut w, pred, python)?;
    plan.finish(&mut w, &mut written)?;
    w.close().map_err(ms_err)?;
    Ok((written, reads))
}

fn attempt_id() -> String {
    use std::sync::atomic::{AtomicU64, Ordering};
    static NEXT: AtomicU64 = AtomicU64::new(0);
    let now = std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .unwrap_or_default();
    format!(
        "{:x}-{:x}-{:x}",
        now.as_nanos(),
        std::process::id(),
        NEXT.fetch_add(1, Ordering::Relaxed)
    )
}

fn open_target(ms: &Path) -> Result<TableWriter, String> {
    if input::is_source(ms) {
        return Err(format!(
            "{}: the model column is written into an MS only",
            ms.display()
        ));
    }
    let mut w =
        TableWriter::open_to_check(ms, 10, std::time::Duration::from_secs(1)).map_err(ms_err)?;
    w.explicit_publication();
    Ok(w)
}

/// All fallible selection and publication planning precedes every begin.
struct Plan {
    column: String,
    spec: Option<NewColumn>,
    target: Target,
    mapped: Vec<usize>,
    revision: i64,
    marks: ModelMarks,
    mark_seconds: f64,
    begin_seconds: f64,
}

impl Plan {
    #[allow(clippy::too_many_arguments)]
    fn prepare(
        w: &mut TableWriter,
        band: input::Band,
        sel: &Selection,
        column: &str,
        pred: &Predictor,
        layout: &Layout,
        id: &str,
        command: &str,
    ) -> Result<Self, String> {
        w.explicit_publication();
        let table = Table::open_with_rows(&w.dir, Some(w.nrows)).map_err(ms_err)?;
        if band.rows_total != w.nrows {
            return Err("row count changed before prediction".into());
        }
        pred.check_centre(band.phase_dir)?;
        let (a, b) = input::parallel_hand_indices(&band.correlations)?;
        let nchan = band.freq.len();
        let ncorr = band.correlations.len();
        if pred.map.len() != nchan {
            return Err(format!(
                "the channel map has {} channels, the MS {nchan}",
                pred.map.len()
            ));
        }
        let rows = input::selected_locked(&table, sel)?;
        let per_chunk = layout
            .chunk_rows
            .unwrap_or(chunk_rows(nchan * ncorr) as u64)
            .max(1);
        #[cfg(test)]
        let per_chunk = if std::env::var_os("MODEL_KILL_AT").is_some() {
            32
        } else {
            per_chunk
        };
        let per_block = layout.block_rows.unwrap_or(block_rows(nchan)).max(1);
        pred.check(&[], &band.freq)?;
        input::check_locked_uvw(&table, &rows, per_block, per_chunk, |uvw| {
            pred.check(uvw, &band.freq)
        })?;
        let revision = w.revision().map_err(ms_err)?;
        let mapped: Vec<usize> = (0..nchan).filter(|&c| pred.map[c].is_some()).collect();
        let start = Instant::now();
        let marks = ModelMarks::prepare(
            &table,
            id,
            command,
            column,
            [ncorr as i64, nchan as i64],
            &rows,
            &mapped,
            w.dat.column(column).is_err(),
        )
        .map_err(ms_err)?;
        let mark_seconds = start.elapsed().as_secs_f64();
        let target = Target {
            band,
            hands: (a, b),
            rows,
            per_chunk,
            per_block,
            unread: mapped.len() == nchan && !layout.read_first,
        };
        let spec = check_column(w, column, &target, marks.initialize)?;
        Ok(Self {
            column: column.into(),
            spec,
            target,
            mapped,
            revision,
            marks,
            mark_seconds,
            begin_seconds: 0.0,
        })
    }

    fn begin(&mut self, w: &mut TableWriter) -> Result<(), String> {
        let t = Instant::now();
        w.publish(
            "begin",
            self.revision + 1,
            Some(std::mem::take(&mut self.marks.begin)),
        )
        .map_err(ms_err)?;
        self.begin_seconds = t.elapsed().as_secs_f64();
        Ok(())
    }

    fn finish(&mut self, w: &mut TableWriter, written: &mut Written) -> Result<(), String> {
        let t = Instant::now();
        w.publish("finish", self.revision + 2, self.marks.finish.take())
            .map_err(ms_err)?;
        written.finish_seconds = t.elapsed().as_secs_f64();
        Ok(())
    }

    fn write(
        &self,
        w: &mut TableWriter,
        pred: &Predictor,
        python: bool,
    ) -> Result<(Written, Vec<u64>), String> {
        let column = self.column.as_str();
        let target = &self.target;
        let (rows, band, mapped) = (&target.rows, &target.band, &self.mapped);
        let (a, b) = target.hands;
        let (ncorr, nchan) = (band.correlations.len(), band.freq.len());
        let nrows = w.nrows;
        let shape = [ncorr as i64, nchan as i64];
        let added = self.spec.is_some();
        if let Some(spec) = &self.spec {
            boundary("add", "before");
            w.add_column(spec).map_err(ms_err)?;
            if python && column != "MODEL_DATA" {
                let data = w.dat.column("DATA").map_err(ms_err)?;
                let dest = w.dat.column(column).map_err(ms_err)?;
                w.dat.columns[dest].keywords = w.dat.columns[data].keywords.clone();
            }
            boundary("add", "after");
            boundary("schema", "before flush");
            w.flush().map_err(ms_err)?;
            boundary("schema", "after flush");
        } else if !python && !rows.is_empty() {
            w.enable_model_puts(column).map_err(ms_err)?;
        }
        let initializing = self.marks.initialize;
        let mut covered = 0;
        let mut initialized = 0;
        let mut reads = Vec::new();
        let corr_bytes = ncorr * 8;
        let row_bytes = nchan * corr_bytes;
        let mut scratch_bytes: Vec<u8> = Vec::new();
        let mut blocks = 0;
        target.for_each_span(initializing, |range, block| {
            let vis = if block.is_empty() {
                Vec::new()
            } else {
                let uvw = input::uvw_of(block, target.per_chunk, |rows| {
                    w.read_rows("UVW", rows, None).map_err(ms_err)
                })?;
                blocks += 1;
                pred.predict(&uvw, &band.freq)?
            };
            for step in target.steps(range, block, initializing) {
                let (at, count) = (step.at, step.count);
                let fresh_zero = !step.read;
                let mut read_buf = if fresh_zero {
                    scratch_bytes.clear();
                    scratch_bytes.resize(count as usize * row_bytes, 0);
                    Vec::new()
                } else {
                    reads.push(at);
                    w.read_model_storage(column, at, count)
                        .map_err(ms_err)?
                        .bytes
                };
                let bytes: &mut [u8] = if fresh_zero {
                    &mut scratch_bytes
                } else {
                    &mut read_buf
                };
                if bytes.len() != count as usize * row_bytes {
                    return Err(format!("{column}: unexpected cell size at row {at}"));
                }
                if initializing {
                    if at != initialized {
                        return Err("gap in model initialization".into());
                    }
                    initialized += count;
                }
                for next in step.first..step.end {
                    if rows.get(covered) != Some(&block[next]) {
                        return Err("model row out of order".into());
                    }
                    covered += 1;
                    let r = (block[next] - at) as usize;
                    let row = &mut bytes[r * row_bytes..(r + 1) * row_bytes];
                    for &c in mapped {
                        let v = vis[next * nchan + c];
                        let cell = &mut row[c * corr_bytes..(c + 1) * corr_bytes];
                        if !fresh_zero {
                            cell.fill(0);
                        }
                        let re = v.re.to_ne_bytes();
                        let im = v.im.to_ne_bytes();
                        cell[a * 8..a * 8 + 4].copy_from_slice(&re);
                        cell[a * 8 + 4..a * 8 + 8].copy_from_slice(&im);
                        if b != a {
                            cell[b * 8..b * 8 + 4].copy_from_slice(&re);
                            cell[b * 8 + 4..b * 8 + 8].copy_from_slice(&im);
                        }
                    }
                }
                boundary("put", "before");
                w.put_column(column, at, count, &shape, bytes)
                    .map_err(ms_err)?;
                boundary("put", "after");
                boundary("chunk", "before flush");
                w.flush().map_err(ms_err)?;
                boundary("chunk", "after flush");
            }
            Ok(())
        })?;
        if covered != rows.len() || (initializing && initialized != nrows) {
            return Err("incomplete model coverage".into());
        }
        boundary("data", "before sync");
        let t = Instant::now();
        if initializing || !rows.is_empty() {
            w.sync_column(column).map_err(ms_err)?;
        }
        let sync_seconds = t.elapsed().as_secs_f64();
        boundary("data", "after sync");
        let written = Written {
            mark_seconds: self.mark_seconds,
            begin_seconds: self.begin_seconds,
            sync_seconds,
            finish_seconds: 0.0,
            column: column.to_string(),
            added,
            rows_selected: rows.len() as u64,
            rows_total: nrows,
            channels_predicted: mapped.len(),
            blocks,
        };
        Ok((written, reads))
    }
}

/// All joint members share the images and attempt ID, but each uses its
/// own band, row indices and channel map. Hold the writers through all clears.
#[allow(clippy::too_many_arguments)]
pub(super) fn write_joint(
    paths: &[PathBuf],
    sel: &Selection,
    column: &str,
    pred: &mut Predictor,
    bands: Vec<input::Band>,
    range: Option<(usize, usize)>,
    average: usize,
    command: &str,
) -> Result<Vec<(Written, f64)>, String> {
    let id = attempt_id();
    let mut targets = Vec::new();
    for (ms, band) in paths.iter().zip(bands) {
        let t = Instant::now();
        let named = |e: String| format!("{}: {e}", ms.display());
        let mut w = open_target(ms).map_err(named)?;
        pred.map = channel_map(&band.freq, range, average, pred.models.len()).map_err(named)?;
        let plan = Plan::prepare(
            &mut w,
            band,
            sel,
            column,
            pred,
            &Layout::default(),
            &id,
            command,
        )
        .map_err(named)?;
        targets.push((w, plan, pred.map.clone(), t.elapsed().as_secs_f64()));
    }
    for (w, plan, ..) in &mut targets {
        plan.begin(w)?;
    }
    let mut out = Vec::new();
    for (w, plan, map, elapsed) in &mut targets {
        let t = Instant::now();
        pred.map = std::mem::take(map);
        let (written, _) = plan.write(w, pred, false)?;
        let seconds = *elapsed + written.begin_seconds + t.elapsed().as_secs_f64();
        out.push((written, seconds));
    }
    for ((w, plan, ..), (written, seconds)) in targets.iter_mut().zip(&mut out) {
        plan.finish(w, written)?;
        *seconds += written.finish_seconds;
    }
    for (w, ..) in targets {
        w.close().map_err(ms_err)?;
    }
    Ok(out)
}

/// Write through Python's already locked WriteBack session. The predictor
/// and selection were checked before its flag backup (#655). Check again
/// under the lock. Return the merge reads for the #481 regression test.
#[allow(clippy::too_many_arguments)]
pub fn write_session(
    mut w: TableWriter,
    band: input::Band,
    sel: &Selection,
    column: &str,
    pred: &Predictor,
    rows: &[u64],
    chunk_rows: u64,
    block_rows: usize,
    read_first: bool,
    command: &str,
) -> Result<Vec<u64>, String> {
    let layout = Layout {
        chunk_rows: Some(chunk_rows),
        block_rows: Some(block_rows),
        read_first,
    };
    let plan = Plan::prepare(
        &mut w,
        band,
        sel,
        column,
        pred,
        &layout,
        &attempt_id(),
        command,
    )?;
    if plan.target.rows != rows {
        return Err("model selection changed before write".into());
    }
    write_single(w, plan, pred, true).map(|(_, reads)| reads)
}

#[cfg(test)]
pub(crate) mod tests {
    use super::*;
    use std::io::{BufRead, Read, Write};
    use std::process::{Child, Command, Stdio};

    // A real subprocess, stopped before/after the actual operation. Only the
    // test binary can pause. The parent either kills it or lets it continue.
    pub(crate) fn boundary(phase: &str, event: &str) {
        static HITS: std::sync::atomic::AtomicUsize = std::sync::atomic::AtomicUsize::new(0);
        if let Ok(want) = std::env::var("MODEL_KILL_AT")
            && want == format!("{phase} {event}")
            && HITS.fetch_add(1, std::sync::atomic::Ordering::Relaxed) + 1
                == std::env::var("MODEL_HIT")
                    .unwrap()
                    .parse::<usize>()
                    .unwrap()
        {
            println!("MODEL PAUSED");
            std::io::stdout().flush().unwrap();
            std::io::stdin().read_exact(&mut [0]).unwrap();
        }
    }

    #[test]
    fn interrupted_child() {
        if let Ok(args) = std::env::var("MODEL_TEST_ARGS") {
            let args: Vec<String> = serde_json::from_str(&args).unwrap();
            std::process::exit(crate::gemclean::cli::main(&args));
        }
    }

    fn child_command(args: &[String]) -> Command {
        let mut cmd = Command::new(std::env::current_exe().unwrap());
        cmd.args([
            "--exact",
            "gemclean::predict::tests::interrupted_child",
            "--nocapture",
        ])
        .env("MODEL_TEST_ARGS", serde_json::to_string(args).unwrap());
        cmd
    }

    fn paused(args: &[String], at: &str, hit: usize) -> Child {
        let mut child = child_command(args)
            .env("MODEL_KILL_AT", at)
            .env("MODEL_HIT", hit.to_string())
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::piped())
            .spawn()
            .unwrap();
        let mut log = String::new();
        let mut reader = std::io::BufReader::new(child.stdout.as_mut().unwrap());
        loop {
            if reader.read_line(&mut log).unwrap() == 0 {
                let output = child.wait_with_output().unwrap();
                panic!(
                    "missed {at} #{hit}: {log} {}",
                    String::from_utf8_lossy(&output.stderr)
                );
            }
            if log.ends_with("MODEL PAUSED\n") {
                break;
            }
        }
        child
    }

    fn args(dir: &Path, predict: bool, column: &str, joint: bool) -> Vec<String> {
        let mut args = vec!["-name".into(), dir.join("sky").display().to_string()];
        if predict {
            args.push("-predict".into());
        } else {
            args.extend(
                "-size 64 64 -scale 20asec -niter 2 -weight natural -data-column DATA"
                    .split_whitespace()
                    .map(String::from),
            );
        }
        args.extend(
            "-j 1 -field 0 -channel-range 1 4 -model-column"
                .split_whitespace()
                .map(String::from),
        );
        args.push(column.into());
        args.push(dir.join("a.ms").display().to_string());
        if joint {
            args.push(dir.join("b.ms").display().to_string());
        }
        args
    }

    fn run(args: &[String]) {
        assert_eq!(crate::gemclean::cli::main(args), 0, "{args:?}");
    }

    fn model(ms: &Path, column: &str) -> Vec<u8> {
        Table::open(ms)
            .unwrap()
            .read_column(column, 0, 0)
            .unwrap()
            .bytes
    }

    fn setup(dir: &Path, existing: bool) -> Vec<String> {
        let a = dir.join("a.ms");
        write_run_case(&a, existing);
        let mut image = args(dir, false, "MODEL_DATA", false);
        image.insert(0, "-no-update-model-required".into());
        run(&image);
        args(dir, true, "MODEL_DATA", false)
    }

    fn blocked(ms: &Path, name: &str) {
        let table = Table::open(ms).unwrap();
        let cut =
            |row, corr, chan| table.read_column_slice(name, row, 1, Some(&[(corr, 1), (chan, 1)]));
        for corr in 0..4 {
            let e = cut(2, corr, 1).unwrap_err().to_string();
            assert!(
                e.contains("SNEL_PENDING")
                    && e.contains("rerun `gemclean -name")
                    && e.contains("-channel-range 1 4"),
                "{e}"
            );
        }
        for outside in [cut(0, 0, 1), cut(2, 0, 0), cut(2, 0, 4)] {
            assert!(outside.unwrap_err().to_string().contains("SNEL_PENDING"));
        }
        table.read_column("DATA", 0, 0).unwrap();
    }

    #[test]
    fn kill_model_writes() {
        for predict in [false, true] {
            for existing in [false, true] {
                let root = fresh_dir("model-kill");
                let seed = root.join("seed");
                setup(&seed, existing);
                let dir = root.join("work");
                let name = if existing { "MODEL_DATA" } else { "ALT_SKY" };
                let cmd = args(&dir, predict, name, false);
                copy_dir(&seed, &dir);
                run(&cmd);
                let ms = dir.join("a.ms");
                let want = model(&ms, name);
                // A leading and trailing default span on a fresh column,
                // two 32-row chunks over the selected rows on either path.
                let last = if existing { 2 } else { 4 };
                let mut cuts = vec![
                    ("begin before rename", 1),
                    ("begin after rename", 1),
                    ("data before sync", 1),
                    ("data after sync", 1),
                    ("finish before rename", 1),
                    ("finish after rename", 1),
                ];
                if !existing {
                    cuts.extend([
                        ("add before", 1),
                        ("add after", 1),
                        ("schema before flush", 1),
                        ("schema before rename", 1),
                        ("schema after rename", 1),
                        ("schema after flush", 1),
                    ]);
                }
                for hit in [1, last] {
                    for event in [
                        "put before",
                        "put after",
                        "chunk before flush",
                        "chunk after flush",
                    ] {
                        cuts.push((event, hit));
                    }
                }
                for (at, hit) in cuts {
                    std::fs::remove_dir_all(&dir).unwrap();
                    copy_dir(&seed, &dir);
                    let mut child = paused(&cmd, at, hit);
                    child.kill().unwrap();
                    assert!(!child.wait().unwrap().success());
                    match at {
                        "begin before rename" => {
                            assert!(Table::open(&ms).unwrap().pending().is_none());
                            if existing {
                                assert_eq!(model(&ms, name), model(&seed.join("a.ms"), name));
                            } else {
                                assert!(Table::open(&ms).unwrap().column(name).is_err());
                            }
                        }
                        "finish after rename" => assert_eq!(model(&ms, name), want),
                        _ => blocked(&ms, name),
                    }
                    run(&cmd);
                    assert!(Table::open(&ms).unwrap().pending().is_none());
                    assert_eq!(model(&ms, name), want, "{at} #{hit}");
                }
                std::fs::remove_dir_all(root).unwrap();
            }
        }
    }

    fn implicit_corrected_args(root: &Path, joint: bool) -> Vec<String> {
        let mut cmd = args(root, false, "CORRECTED_DATA", joint);
        let i = cmd.iter().position(|s| s == "-data-column").unwrap();
        cmd.drain(i..i + 2);
        cmd
    }

    #[test]
    fn implicit_data_survives_creation_of_corrected_data() {
        let root = fresh_dir("model-implicit");
        let seed = root.join("seed.ms");
        let ms = root.join("a.ms");
        write_run_case(&seed, false);
        let name = "CORRECTED_DATA";
        let cmd = implicit_corrected_args(&root, false);
        copy_dir(&seed, &ms);
        run(&cmd);
        let want = model(&ms, name);
        for at in ["begin after rename", "schema after flush"] {
            std::fs::remove_dir_all(&ms).unwrap();
            copy_dir(&seed, &ms);
            let mut child = paused(&cmd, at, 1);
            child.kill().unwrap();
            child.wait().unwrap();
            blocked(&ms, name);
            run(&cmd);
            assert_eq!(model(&ms, name), want);
        }
        std::fs::remove_dir_all(root).unwrap();
    }

    // Only the second mark remains after the first clear. A joint command
    // can reach this point with either an init or an update on that MS.
    fn split_corrected_write(root: &Path, existing: bool) -> Vec<String> {
        let a = root.join("a.ms");
        let b = root.join("b.ms");
        write_run_case(&a, false);
        copy_dir(&a, &b);
        if existing {
            let mut seed = args(root, false, "CORRECTED_DATA", false);
            *seed.last_mut().unwrap() = b.display().to_string();
            run(&seed);
        }
        let cmd = implicit_corrected_args(root, true);
        let mut child = paused(&cmd, "finish after rename", 1);
        child.kill().unwrap();
        child.wait().unwrap();
        assert!(Table::open(&a).unwrap().pending().is_none());
        let table = Table::open(&b).unwrap();
        let attempt = table.pending().unwrap().attempt("CORRECTED_DATA").unwrap();
        let kind = if existing {
            "model update "
        } else {
            "model init "
        };
        assert!(attempt.operation.starts_with(kind));
        blocked(&b, "CORRECTED_DATA");
        cmd
    }

    #[test]
    fn implicit_input_retries_corrected_data_init_after_first_clear() {
        let root = fresh_dir("model-split-init");
        let cmd = split_corrected_write(&root, false);
        let name = "CORRECTED_DATA";
        let want = model(&root.join("a.ms"), name);
        run(&cmd);
        for ms in ["a.ms", "b.ms"] {
            assert_eq!(model(&root.join(ms), name), want);
        }
        std::fs::remove_dir_all(root).unwrap();
    }

    #[test]
    fn implicit_input_refuses_corrected_data_update_after_first_clear() {
        let root = fresh_dir("model-split-update");
        let cmd = split_corrected_write(&root, true);
        let before = files(&root);
        let out = child_command(&cmd).output().unwrap();
        let error = String::from_utf8_lossy(&out.stderr);
        assert_eq!(out.status.code(), Some(2), "{error}");
        assert!(
            error.contains("SNEL_PENDING: model write to CORRECTED_DATA was interrupted"),
            "{error}"
        );
        assert!(error.contains("give -data-column explicitly"), "{error}");
        assert!(
            error.contains("CORRECTED_DATA was partly overwritten"),
            "{error}"
        );
        assert!(
            error.contains("cannot reproduce the original implicit input"),
            "{error}"
        );
        assert!(!error.contains("rerun `gemclean"), "{error}");
        assert!(files(&root) == before);
        std::fs::remove_dir_all(root).unwrap();
    }

    #[test]
    fn joint_marks_and_split_clear() {
        let root = fresh_dir("model-joint");
        setup(&root, true);
        let a = root.join("a.ms");
        let b = root.join("b.ms");
        copy_dir(&a, &b);
        let name = "MODEL_DATA";
        let cmd = args(&root, true, name, true);
        let old = model(&a, name);
        let mut child = paused(&cmd, "begin after rename", 2);
        child.kill().unwrap();
        child.wait().unwrap();
        let id = |path: &Path| {
            Table::open(path).unwrap().pending().unwrap().attempts[0]
                .id
                .clone()
        };
        assert_eq!(id(&a), id(&b));
        // A single-member rerun has the same local selection, but cannot
        // finish a joint attempt.
        assert_eq!(
            crate::gemclean::cli::main(&args(&root, true, name, false)),
            2
        );
        assert_eq!(id(&a), id(&b));
        for path in [&a, &b] {
            blocked(path, name);
            assert_eq!(
                Table::open(path)
                    .unwrap()
                    .read_storage(name, 0, 0, None)
                    .unwrap()
                    .bytes,
                old
            );
        }
        let mut child = paused(&cmd, "finish after rename", 1);
        child.kill().unwrap();
        child.wait().unwrap();
        let first = model(&a, name);
        blocked(&b, name);
        assert_eq!(
            Table::open(&b)
                .unwrap()
                .read_storage(name, 0, 0, None)
                .unwrap()
                .bytes,
            first
        );
        run(&cmd);
        assert_eq!(model(&a, name), first);
        assert_eq!(model(&b, name), first);
        std::fs::remove_dir_all(root).unwrap();
    }

    #[test]
    fn interrupted_initialization_requires_the_whole_rerun() {
        let root = fresh_dir("model-defaults");
        let cmd = setup(&root, false);
        let ms = root.join("a.ms");
        let seed = root.join("seed.ms");
        copy_dir(&ms, &seed);
        run(&cmd);
        let want = model(&ms, "MODEL_DATA");
        std::fs::remove_dir_all(&ms).unwrap();
        copy_dir(&seed, &ms);
        for (at, hit) in [("chunk after flush", 2), ("put before", 1)] {
            let mut child = paused(&cmd, at, hit);
            child.kill().unwrap();
            child.wait().unwrap();
            blocked(&ms, "MODEL_DATA");
            let t = Table::open(&ms).unwrap();
            assert_eq!(t.pending().unwrap().attempts.len(), 1);
            assert!(
                t.pending().unwrap().attempts[0]
                    .operation
                    .starts_with("model init ")
            );
        }
        let mut partial = cmd.clone();
        let i = partial.iter().position(|s| s == "-channel-range").unwrap();
        partial[i + 2] = "2".into();
        let before = files(&ms);
        assert_eq!(crate::gemclean::cli::main(&partial), 2);
        assert!(files(&ms) == before);
        run(&cmd);
        assert_eq!(model(&ms, "MODEL_DATA"), want);
        std::fs::remove_dir_all(root).unwrap();
    }

    #[test]
    fn same_command_cannot_clear_after_uvw_selection_changes() {
        let root = fresh_dir("model-uvw");
        let mut cmd = setup(&root, true);
        cmd.splice(2..2, ["-minuvw-m".into(), "1".into()]);
        let ms = root.join("a.ms");
        let mut child = paused(&cmd, "chunk after flush", 1);
        child.kill().unwrap();
        child.wait().unwrap();
        // Remove row 2 from the cut, keeping all row identifiers.
        let uvw = Table::open(&ms).unwrap().read_column("UVW", 0, 3).unwrap();
        put(&ms, "UVW", 3, &[3], &[0.0; 9]);
        let before = files(&ms);
        assert_eq!(crate::gemclean::cli::main(&cmd), 2);
        assert!(files(&ms) == before);
        blocked(&ms, "MODEL_DATA");
        let original: Vec<_> = uvw
            .bytes
            .as_chunks::<8>()
            .0
            .iter()
            .copied()
            .map(f64::from_ne_bytes)
            .collect();
        put(&ms, "UVW", 3, &[3], &original);
        run(&cmd);
        assert!(Table::open(&ms).unwrap().pending().is_none());
        std::fs::remove_dir_all(root).unwrap();
    }

    #[cfg(windows)]
    #[test]
    fn pinned_headers() {
        use std::os::windows::fs::OpenOptionsExt;
        for at in ["begin before rename", "finish before rename"] {
            for share in [3, 7] {
                let root = fresh_dir("model-pinned");
                let cmd = setup(&root, true);
                let ms = root.join("a.ms");
                let old = model(&ms, "MODEL_DATA");
                let mut child = paused(&cmd, at, 1);
                let pin = std::fs::OpenOptions::new()
                    .read(true)
                    .share_mode(share)
                    .open(ms.join("table.dat"))
                    .unwrap();
                child.stdin.take().unwrap().write_all(b"x").unwrap();
                let out = child.wait_with_output().unwrap();
                drop(pin);
                let error = String::from_utf8_lossy(&out.stderr);
                if share == 3 {
                    assert!(
                        !out.status.success() && error.contains("Close readers of table.dat"),
                        "{error}"
                    );
                    if at.starts_with("begin") {
                        assert_eq!(model(&ms, "MODEL_DATA"), old);
                    } else {
                        blocked(&ms, "MODEL_DATA");
                    }
                    run(&cmd);
                } else {
                    assert!(out.status.success(), "{error}");
                }
                assert!(Table::open(&ms).unwrap().pending().is_none());
                std::fs::remove_dir_all(root).unwrap();
            }
        }
    }

    #[test]
    fn channel_map_follows_the_imaging_groups() {
        // Descending band: ascending order is 3, 2, 1, 0, ...
        let freq: Vec<f64> = (0..8).map(|i| 1.0e9 - i as f64 * 1e6).collect();
        let all = channel_map(&freq, None, 1, 1).unwrap();
        assert!(all.iter().all(|&k| k == Some(0)));
        let four = channel_map(&freq, None, 1, 4).unwrap();
        // Output channel 0 holds the two lowest frequencies (channels 7, 6).
        assert_eq!(four[7], Some(0));
        assert_eq!(four[6], Some(0));
        assert_eq!(four[0], Some(3));
        let ranged = channel_map(&freq, Some((2, 6)), 1, 2).unwrap();
        assert_eq!(ranged[7], None);
        assert_eq!(ranged[6], None);
        assert_eq!(ranged[5], Some(0));
        assert_eq!(ranged[2], Some(1));
        assert_eq!(ranged[1], None);
        let averaged = channel_map(&freq, None, 3, 2).unwrap();
        // Averaged groups (ascending): {7,6,5}, {4,3,2}, {1,0}; two output
        // channels of three averaged channels: [0], [1, 2].
        assert_eq!(averaged[5], Some(0));
        assert_eq!(averaged[4], Some(1));
        assert_eq!(averaged[0], Some(1));
    }

    #[test]
    fn blocks_and_chunks() {
        assert_eq!(block_rows(512), (1 << 27) / 512);
        assert_eq!(chunk_rows(4096 * 4), 512);
        assert_eq!(chunk_rows(1 << 30), 64);
    }

    #[test]
    fn a_centred_point_predicts_its_flux() {
        let n = 64;
        let mut pixels = vec![0.0; n * n];
        pixels[(n / 2) * n + n / 2] = 2.5;
        let model = ModelImage {
            path: PathBuf::from("m"),
            n,
            scale: (2.0f64 / 3600.0).to_radians(),
            centre: (0.0, -0.5),
            frequency: None,
            pixels,
        };
        let freq = vec![1.0e9, 1.1e9];
        let pred = Predictor::new(vec![model], vec![Some(0), Some(0)], 1e-6, true, false).unwrap();
        let uvw = vec![100.0, -50.0, 3.0, 1000.0, 200.0, -10.0];
        let v = pred.predict(&uvw, &freq).unwrap();
        for x in v {
            assert!((x.re - 2.5).abs() < 1e-5 && x.im.abs() < 1e-5, "{x}");
        }
        assert!(pred.check_centre((std::f64::consts::TAU, -0.5)).is_ok());
        assert!(pred.check_centre((0.0, -0.4)).is_err());
        // An undersized explicit grid, also with nothing to predict (#655).
        let mut pred = pred;
        pred.opts.kernel = Some(crate::wgridder::KernelChoice {
            index: 0,
            nu: 96,
            nv: 48,
        });
        assert!(pred.predict(&[], &freq).is_err());
        pred.models[0].pixels.fill(0.0);
        assert!(pred.predict(&uvw, &freq).is_err());
    }

    /// Every file under `dir`, by its path relative to it.
    fn files(dir: &Path) -> std::collections::BTreeMap<String, Vec<u8>> {
        fn walk(at: &Path, root: &Path, out: &mut std::collections::BTreeMap<String, Vec<u8>>) {
            for e in std::fs::read_dir(at).unwrap() {
                let p = e.unwrap().path();
                if p.is_dir() {
                    walk(&p, root, out);
                } else {
                    let name = p.strip_prefix(root).unwrap().to_string_lossy();
                    out.insert(name.replace('\\', "/"), std::fs::read(&p).unwrap());
                }
            }
        }
        let mut out = std::collections::BTreeMap::new();
        walk(dir, dir, &mut out);
        out
    }

    fn copy_dir(from: &Path, to: &Path) {
        std::fs::create_dir_all(to).unwrap();
        for e in std::fs::read_dir(from).unwrap() {
            let p = e.unwrap().path();
            let q = to.join(p.file_name().unwrap());
            if p.is_dir() {
                copy_dir(&p, &q);
            } else {
                std::fs::copy(&p, &q).unwrap();
            }
        }
    }

    /// 60 rows of 5 channels; the selection (cross-correlations) is rows
    /// 2-7, 10-25, 38-44 and 46-57. With `model`, MODEL_DATA exists in
    /// tiles of 5 rows (the runs start and end inside tiles), every cell
    /// written.
    fn write_run_case(path: &Path, model: bool) -> Vec<u64> {
        let (nrow, nchan) = (60usize, 5usize);
        let auto =
            |r: usize| r < 2 || r == 8 || r == 9 || (26..38).contains(&r) || r == 45 || r >= 58;
        let ant1: Vec<i32> = (0..nrow as i32).map(|r| r % 7).collect();
        let ant2: Vec<i32> = (0..nrow)
            .map(|r| (r % 7) as i32 + i32::from(!auto(r)))
            .collect();
        let uvw: Vec<f64> = (0..3 * nrow)
            .map(|i| (i as f64 * 0.37).sin() * 900.0)
            .collect();
        input::write_ms(
            path,
            &input::MsArrays {
                uvw: &uvw,
                antenna1: &ant1,
                antenna2: &ant2,
                time: &vec![5.0e9; nrow],
                interval: 8.0,
                freq: &[1.0e9, 1.05e9, 1.1e9, 1.15e9, 1.2e9],
                data: &vec![0.5; 2 * nrow * nchan * 4],
                weight_spectrum: &vec![1.0; nrow * nchan * 4],
                antennas: &[[1.0, 2.0, 3.0]; 8],
                dish_diameter: 13.5,
                phase_dir: (1.0, -0.6),
            },
        )
        .unwrap();
        if model {
            let mut w = TableWriter::open(path, 10, std::time::Duration::from_secs(1)).unwrap();
            w.add_column(&NewColumn {
                name: "MODEL_DATA".into(),
                dtype: DataType::Complex.code(),
                array: true,
                ndim: 2,
                shape: vec![4, nchan as i64],
                option: 4,
                max_length: 0,
                comment: String::new(),
                dm_type: "TiledShapeStMan".into(),
                dm_group: "TiledModel".into(),
                default: Vec::new(),
                manager: NewManager::TiledShape {
                    name: "TiledModel".into(),
                    tile: vec![4, nchan as i64, 5],
                },
            })
            .unwrap();
            w.flush().unwrap();
            let old: Vec<Complex<f32>> = (0..nrow * nchan * 4)
                .map(|i| Complex::new(((i * 7919) % 1013) as f32 * 0.01 - 5.0, 1.0 + i as f32))
                .collect();
            w.put_column(
                "MODEL_DATA",
                0,
                nrow as u64,
                &[4, nchan as i64],
                &complex_bytes(&old),
            )
            .unwrap();
            w.flush().unwrap();
            w.close().unwrap();
        }
        (0..nrow as u64).filter(|&r| !auto(r as usize)).collect()
    }

    fn run_case_predictor(map: Vec<Option<usize>>) -> Predictor {
        let n = 32;
        let mut pixels = vec![0.0; n * n];
        pixels[(n / 2) * n + n / 2] = 1.5;
        pixels[(n / 2 + 3) * n + n / 2 - 5] = 0.25;
        let model = ModelImage {
            path: PathBuf::from("m"),
            n,
            scale: (2.0f64 / 3600.0).to_radians(),
            centre: (1.0, -0.6),
            frequency: None,
            pixels,
        };
        Predictor::new(vec![model], map, 1e-6, true, false).unwrap()
    }

    /// Issue #481: a chunk whose selected rows are consecutive is not read
    /// first, and only those rows are written; the MS is, file by file
    /// (`table.lock` included), the one the read-first path leaves.
    #[test]
    fn runs_of_rows_are_written_unread_with_the_same_bytes() {
        let dir = std::env::temp_dir().join(format!("gemclean-model-481-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir_all(&dir).unwrap();
        let ms = dir.join("x.ms");
        let selected = write_run_case(&ms, true);
        let old = files(&ms);
        let sel = Selection::default();
        assert_eq!(input::selected_rows(&ms, &sel).unwrap(), selected);
        let all = vec![Some(0); 5];
        let partial = vec![None, Some(0), Some(0), Some(0), None];
        // One block: the chunks of 8 rows start at row 2. [2, 10) and
        // [34, 42) hold a run that is part of the chunk, [10, 18) and
        // [18, 26) are selected wholly, [26, 34) holds nothing, [42, 50) has
        // a gap. Blocks of 20 selected rows: the chunks start again at rows
        // 24 and 57, and [40, 48) has the gap.
        let every: Vec<u64> = vec![2, 10, 18, 34, 42, 50];
        let blocked: Vec<u64> = vec![2, 10, 18, 24, 32, 40, 48, 56, 57];
        // Name, channel map, block rows, and the chunks read before and after.
        let cases = [
            ("all", &all, None, &every, vec![42u64]),
            ("partial", &partial, None, &every, every.clone()),
            ("blocks", &all, Some(20), &blocked, vec![40]),
        ];
        for (name, map, block_rows, before, after) in cases {
            let pred = run_case_predictor(map.clone());
            let mut results = Vec::new();
            for read_first in [true, false] {
                let copy = dir.join(format!("{name}-{read_first}")).join("x.ms");
                copy_dir(&ms, &copy);
                let layout = Layout {
                    chunk_rows: Some(8),
                    block_rows,
                    read_first,
                };
                let (w, reads) =
                    write_model_column_with(&copy, &sel, "MODEL_DATA", &pred, &layout).unwrap();
                assert!(!w.added);
                assert_eq!(w.rows_selected, selected.len() as u64);
                results.push((reads, files(&copy)));
            }
            assert_eq!(&results[0].0, before, "{name}: chunks read before");
            assert_eq!(results[1].0, after, "{name}: chunks read after");
            assert_eq!(
                results[0].1.keys().collect::<Vec<_>>(),
                results[1].1.keys().collect::<Vec<_>>()
            );
            for (file, bytes) in &results[0].1 {
                assert!(bytes == &results[1].1[file], "{name}: {file} differs");
            }
            // The write did change the column (and the lock file's record).
            assert!(results[1].1["table.lock"] != old["table.lock"], "{name}");
            assert!(
                results[1]
                    .1
                    .iter()
                    .any(|(f, b)| f.contains("_TSM") && b != &old[f])
            );
        }
        // The cells: selected rows hold the prediction in both hands and 0
        // in the others, the rest their old values.
        let copy = dir.join("all-false").join("x.ms");
        let mut r = TableWriter::open(&copy, 10, std::time::Duration::from_secs(1)).unwrap();
        let now = complex_of(&r.read_column("MODEL_DATA", 0, 60).unwrap().bytes);
        let mut o = TableWriter::open(&ms, 10, std::time::Duration::from_secs(1)).unwrap();
        let was = complex_of(&o.read_column("MODEL_DATA", 0, 60).unwrap().bytes);
        for row in 0..60usize {
            let (x, y) = (
                &now[row * 20..(row + 1) * 20],
                &was[row * 20..(row + 1) * 20],
            );
            if selected.contains(&(row as u64)) {
                for cell in x.chunks(4) {
                    assert!(cell[0] == cell[3] && cell[0].re > 1.0, "row {row}");
                    assert!(cell[1].norm() == 0.0 && cell[2].norm() == 0.0, "row {row}");
                }
            } else {
                assert!(x == y, "row {row} is outside the selection");
            }
        }
        drop((r, o));
        // A column added by the call is initialised in one pass either way.
        let bare = dir.join("bare.ms");
        write_run_case(&bare, false);
        let mut added = Vec::new();
        for read_first in [true, false] {
            let fresh = dir.join(format!("added-{read_first}")).join("x.ms");
            copy_dir(&bare, &fresh);
            let layout = Layout {
                chunk_rows: Some(8),
                block_rows: None,
                read_first,
            };
            let pred = run_case_predictor(all.clone());
            let (w, reads) =
                write_model_column_with(&fresh, &sel, "MODEL_DATA", &pred, &layout).unwrap();
            assert!(w.added && reads.is_empty());
            added.push(files(&fresh));
        }
        assert!(added[0] == added[1]);
        std::fs::remove_dir_all(&dir).unwrap();
    }

    /// Overwrite rows `0..rows` of a double column.
    fn put(table: &Path, column: &str, rows: u64, shape: &[i64], values: &[f64]) {
        let bytes: Vec<u8> = values.iter().flat_map(|v| v.to_ne_bytes()).collect();
        let mut w = TableWriter::open(table, 10, std::time::Duration::from_secs(1)).unwrap();
        w.put_column(column, 0, rows, shape, &bytes).unwrap();
        w.flush().unwrap();
        w.close().unwrap();
    }

    fn fresh_dir(name: &str) -> PathBuf {
        let dir = std::env::temp_dir().join(format!("{name}-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir_all(&dir).unwrap();
        dir
    }

    /// `run_case_predictor` with an `n × n` model.
    fn sized_predictor(n: usize) -> Predictor {
        let mut pred = run_case_predictor(vec![Some(0); 5]);
        pred.models[0].n = n;
        pred.models[0].pixels = vec![0.0; n * n];
        pred.models[0].pixels[(n / 2) * n + n / 2] = 1.5;
        pred.opts = Options {
            nx: n,
            ny: n,
            epsilon: 1e-4,
            ..pred.opts
        };
        pred
    }

    /// Issue #655: every refusal that does not depend on the data leaves the
    /// table as it was, for each precision, with and without the w-term, with
    /// rows and without, for a model and an empty one, and with MODEL_DATA
    /// missing or holding a nonzero prediction.
    #[test]
    fn every_refused_option_leaves_the_table_unchanged() {
        use crate::wgridder::{KernelChoice, kernel_count, kernel_row};
        let wide = (0..kernel_count())
            .find(|&i| kernel_row(i).unwrap().w == 8)
            .unwrap();
        let on = |n: usize, index, nu, nv| {
            let mut p = sized_predictor(n);
            p.opts.kernel = Some(KernelChoice { index, nu, nv });
            p
        };
        let shape = |nx, ny| {
            let mut p = sized_predictor(32);
            (p.opts.nx, p.opts.ny) = (nx, ny);
            p
        };
        let epsilon = |e| {
            let mut p = sized_predictor(32);
            p.opts.epsilon = e;
            p
        };
        let pixel = |x, y| {
            let mut p = sized_predictor(32);
            (p.opts.pixsize_x, p.opts.pixsize_y) = (x, y);
            p
        };
        let cell = sized_predictor(32).opts.pixsize_x;
        let mut short = sized_predictor(32);
        short.models[0].pixels.pop();
        let mut no_ratio = sized_predictor(32);
        no_ratio.opts.sigma_max = 1.0;
        let mut other_shape = shape(30, 32);
        other_shape.opts.kernel = on(32, 0, 30, 48).opts.kernel;
        let small = "smaller than the 32 x 32 image";
        let refusals = [
            ("grid below the image in u", on(32, 0, 30, 48), small),
            ("grid below the image in v", on(32, 0, 48, 30), small),
            ("odd image", sized_predictor(33), "must be even"),
            ("odd image, given grid", on(33, 0, 48, 48), "must be even"),
            ("odd grid in u", on(32, 0, 49, 48), "must be even"),
            ("odd grid in v", on(32, 0, 48, 49), "must be even"),
            (
                "grid at the ceiling in u",
                on(32, 0, 1 << 20, 48),
                "too large",
            ),
            (
                "grid at the ceiling in v",
                on(32, 0, 48, 1 << 20),
                "too large",
            ),
            (
                "grid below the support in u",
                on(4, wide, 6, 8),
                "too small",
            ),
            (
                "grid below the support in v",
                on(4, wide, 8, 6),
                "too small",
            ),
            ("no such kernel", on(32, kernel_count(), 48, 48), "index"),
            ("another shape", other_shape, "of a 32 x 32 model"),
            ("another shape, as many pixels", shape(16, 64), "of a 32"),
            ("pixels missing", short, "1023 pixels"),
            ("no kernel this accurate", epsilon(1e-30), "no appropriate"),
            ("zero accuracy", epsilon(0.0), "epsilon"),
            ("negative accuracy", epsilon(-1e-4), "epsilon"),
            ("undefined accuracy", epsilon(f64::NAN), "epsilon"),
            ("zero pixel", pixel(0.0, cell), "pixel sizes"),
            ("negative pixel", pixel(cell, -cell), "pixel sizes"),
            ("undefined pixel", pixel(f64::NAN, cell), "pixel sizes"),
            ("infinite pixel", pixel(cell, f64::INFINITY), "not finite"),
            ("no image in u", shape(0, 32), "predicted as 0 x 32"),
            ("odd shape in v", shape(32, 33), "predicted as 32 x 33"),
            ("undefined pixel in v", pixel(cell, f64::NAN), "pixel sizes"),
            ("no such oversampling", no_ratio, "no appropriate"),
        ];
        // Support 9, which only f64 takes.
        let f64_only = on(32, 264, 48, 48);
        assert_eq!(kernel_row(264).unwrap().w, 9);
        // The same settings within the limits are written.
        let legal = [sized_predictor(32), on(32, 0, 48, 48), on(4, wide, 8, 8)];
        let dir = fresh_dir("gemclean-refusals-655");
        let selections = [
            Selection::default(),
            Selection {
                min_uvw_m: 1e12,
                ..Selection::default()
            },
        ];
        let arms = |pred: &Predictor| {
            let mut out = Vec::new();
            for single in [true, false] {
                for do_wgridding in [true, false] {
                    for empty in [false, true] {
                        let mut p = pred.clone();
                        (p.single, p.opts.do_wgridding) = (single, do_wgridding);
                        if empty {
                            p.models[0].pixels.fill(0.0);
                        }
                        out.push((p, format!("f32 {single}, w {do_wgridding}, empty {empty}")));
                    }
                }
            }
            out
        };
        let mut count = 0;
        for column in [false, true] {
            // The whole directory: the table and anything beside it.
            let at = dir.join(format!("column-{column}"));
            let ms = at.join("x.ms");
            write_run_case(&ms, column);
            assert!(
                input::selected_rows(&ms, &selections[1])
                    .unwrap()
                    .is_empty()
            );
            let before = files(&at);
            let mut calls = Vec::new();
            for (name, pred, want) in &refusals {
                calls.extend(
                    arms(pred)
                        .into_iter()
                        .map(|(p, arm)| (*name, p, arm, *want)),
                );
            }
            let wide_f32 = arms(&f64_only).into_iter().filter(|(p, _)| p.single);
            calls.extend(wide_f32.map(|(p, arm)| ("wide kernel", p, arm, "support too large")));
            for (name, p, arm, want) in calls {
                for (s, sel) in selections.iter().enumerate() {
                    let what = format!("{name}: {arm}, selection {s}, column {column}");
                    let error = write_model_column(&ms, sel, "MODEL_DATA", &p).expect_err(&what);
                    assert!(error.contains(want), "{what}: {error}");
                    assert!(files(&at) == before, "{what}");
                    count += 1;
                }
            }
            for (k, pred) in legal.iter().enumerate() {
                for (p, arm) in arms(pred) {
                    let copy = dir.join("legal.ms");
                    copy_dir(&ms, &copy);
                    let done = write_model_column(&copy, &selections[0], "MODEL_DATA", &p);
                    assert_eq!(done.expect("legal").added, !column, "{k}: {arm}");
                    std::fs::remove_dir_all(&copy).unwrap();
                }
            }
        }
        assert_eq!(count, 26 * 32 + 16);
        std::fs::remove_dir_all(&dir).unwrap();
    }

    /// Issue #655: so do the refusals that depend on the rows or channels.
    #[test]
    fn refused_data_leave_the_table_unchanged() {
        let dir = fresh_dir("gemclean-data-655");
        let layout = Layout {
            chunk_rows: Some(8),
            block_rows: Some(20),
            read_first: false,
        };
        let sel = Selection::default();
        for column in [false, true] {
            let at = dir.join(format!("column-{column}"));
            // Too many w-planes, in the last block of rows only.
            let planes = at.join("planes.ms");
            let selected = write_run_case(&planes, column);
            let mut far: Vec<f64> = (0..180).map(|i| (i as f64 * 0.37).sin() * 900.0).collect();
            far[3 * *selected.last().unwrap() as usize + 2] = 1e14;
            put(&planes, "UVW", 60, &[3], &far);
            let channels = at.join("channels.ms");
            write_run_case(&channels, column);
            let freq = [1.2e9, 1.15e9, 1.1e9, 1.05e9, 1.0e9];
            put(
                &channels.join("SPECTRAL_WINDOW"),
                "CHAN_FREQ",
                1,
                &[5],
                &freq,
            );
            let before = files(&at);
            for (ms, want) in [(&planes, "too many w planes"), (&channels, "ascending")] {
                for single in [true, false] {
                    let mut pred = sized_predictor(32);
                    pred.single = single;
                    let error = write_model_column_with(ms, &sel, "MODEL_DATA", &pred, &layout)
                        .unwrap_err();
                    assert!(error.contains(want), "{error}");
                    assert!(files(&at) == before, "{want}, f32 {single}");
                }
            }
        }
        std::fs::remove_dir_all(&dir).unwrap();
    }
}
