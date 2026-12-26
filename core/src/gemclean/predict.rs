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
use crate::ms::DataType;
use crate::ms_write::{NewColumn, NewManager, TableWriter};
use crate::wgridder::{self, Options, Real};
use rayon::prelude::*;
use rustfft::num_complex::Complex;
use std::path::{Path, PathBuf};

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

/// Expand complete rows of cached Stokes I to four correlations. Each
/// row has `nchan` cells and the two parallel hands are distinct.
pub fn expand_stokes_i(
    vis: &[Complex<f32>],
    out: &mut [Complex<f32>],
    nchan: usize,
    a: usize,
    b: usize,
) {
    let (cells, tail) = out.as_chunks_mut::<4>();
    assert!(tail.is_empty() && cells.len() == vis.len());
    assert!(nchan > 0 && vis.len().is_multiple_of(nchan));
    assert!(a < 4 && b < 4 && a != b);

    // Choose the layout once per slice. With dynamic indices in the loop
    // even the usual XX, XY, YX, YY case was slower than NumPy at one thread.
    fn write<const A: usize, const B: usize>(src: &[Complex<f32>], dst: &mut [[Complex<f32>; 4]]) {
        for (&i, cell) in src.iter().zip(dst) {
            let mut hands = [Complex::default(); 4];
            hands[A] = i;
            hands[B] = i;
            *cell = hands;
        }
    }
    let fill = match (a.min(b), a.max(b)) {
        (0, 1) => write::<0, 1>,
        (0, 2) => write::<0, 2>,
        (0, 3) => write::<0, 3>,
        (1, 2) => write::<1, 2>,
        (1, 3) => write::<1, 3>,
        (2, 3) => write::<2, 3>,
        _ => unreachable!(),
    };
    // Split once, between rows. Check for a fork before even asking
    // Rayon about the pool: its workers don't survive a fork (#660).
    let mid = vis.len() / nchan / 2 * nchan;
    if mid == 0 || crate::ms::forked() || rayon::current_num_threads() == 1 {
        fill(vis, cells);
    } else {
        let (left, right) = cells.split_at_mut(mid);
        rayon::join(|| fill(&vis[..mid], left), || fill(&vis[mid..], right));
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
) -> Result<Option<NewColumn>, String> {
    let (ncorr, nchan) = (target.band.correlations.len(), target.band.freq.len());
    let cell = ncorr * nchan;
    let shape = vec![ncorr as i64, nchan as i64];
    w.check_close().map_err(ms_err)?;
    if let Ok(index) = w.dat.column(name) {
        let desc = &w.dat.columns[index];
        if desc.dtype != DataType::Complex.code() || !desc.is_array() {
            return Err(format!("{name} exists but is not a complex array column"));
        }
        let first = w.read_column(name, 0, 1).map_err(|e| {
            format!("{name}: row 0 cannot be read ({e}); remove the column or write it first")
        })?;
        if first.bytes.len() != cell * 8 {
            return Err(format!(
                "{name}: row 0 is not a cell of {ncorr} correlations × {nchan} channels; \
                 WSClean would reset it, gemclean refuses (research/g6-predict.md)"
            ));
        }
        for block in target.rows.chunks(target.per_block) {
            for s in target.steps(span(block), block, false) {
                w.check_put(name, s.at, s.count, &shape, s.read)
                    .map_err(|e| {
                        format!("{e}; the model has {ncorr} correlations × {nchan} channels")
                    })?;
            }
        }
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

fn open_for(
    ms: &Path,
    open: fn(&Path, u32, std::time::Duration) -> crate::ms::Result<TableWriter>,
) -> Result<TableWriter, String> {
    open(ms, 10, std::time::Duration::from_secs(1)).map_err(ms_err)
}

/// What [`check_model_column`] found, for [`write_checked_column`]: the rows
/// as runs `(first, count)`, few next to the rows.
pub struct Checked {
    target: Target,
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
    let mut target = target(ms, sel, pred, &Layout::default())?;
    let mut w = open_for(ms, |p, n, wait| TableWriter::open_to_check(p, n, wait))?;
    let checked = check_column(&mut w, column, &target);
    let closed = w.discard().map_err(ms_err);
    checked.and(closed)?;
    let mut runs: Vec<(u64, u64)> = Vec::new();
    for r in std::mem::take(&mut target.rows) {
        match runs.last_mut() {
            Some((first, n)) if *first + *n == r => *n += 1,
            _ => runs.push((r, 1)),
        }
    }
    Ok(Checked { target, runs })
}

/// [`write_model_column`] with the arguments [`check_model_column`] was
/// given: the selected rows are not looked for again, nor their UVW tried
/// before the first write (each prediction still refuses its own).
pub fn write_checked_column(
    ms: &Path,
    column: &str,
    pred: &Predictor,
    checked: Checked,
) -> Result<Written, String> {
    let Checked { mut target, runs } = checked;
    target.rows = runs.iter().flat_map(|&(r, n)| r..r + n).collect();
    write_target(ms, column, pred, &target).map(|(w, _)| w)
}

fn target(ms: &Path, sel: &Selection, pred: &Predictor, layout: &Layout) -> Result<Target, String> {
    if input::is_source(ms) {
        return Err(format!(
            "{}: the model column is written into an MS only; a store is read, \
             not written, by gemclean (research/msv4-image.md)",
            ms.display()
        ));
    }
    let band = input::band(ms, sel)?;
    pred.check_centre(band.phase_dir)?;
    let hands = input::parallel_hand_indices(&band.correlations)?;
    let nchan = band.freq.len();
    let ncorr = band.correlations.len();
    if pred.map.len() != nchan {
        return Err(format!(
            "the channel map has {} channels, the MS {nchan}",
            pred.map.len()
        ));
    }
    let rows = input::selected_rows(ms, sel)?;
    let per_chunk = layout
        .chunk_rows
        .unwrap_or(chunk_rows(nchan * ncorr) as u64)
        .max(1);
    let per_block = layout.block_rows.unwrap_or(block_rows(nchan)).max(1);
    // Every refusal comes before the table is opened for writing, so that it
    // does not leave a column of zeros or half a prediction (issue #655).
    pred.check(&[], &band.freq)?;
    input::selected_uvw(ms, &rows, per_block, per_chunk, |uvw| {
        pred.check(uvw, &band.freq)
    })?;
    Ok(Target {
        band,
        hands,
        rows,
        per_chunk,
        per_block,
        unread: pred.map.iter().all(Option::is_some) && !layout.read_first,
    })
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
    write_target(ms, column, pred, &target(ms, sel, pred, layout)?)
}

fn write_target(
    ms: &Path,
    column: &str,
    pred: &Predictor,
    target: &Target,
) -> Result<(Written, Vec<u64>), String> {
    let mut w = open_for(ms, |p, n, wait| TableWriter::open(p, n, wait))?;
    if w.nrows != target.band.rows_total {
        w.discard().map_err(ms_err)?;
        return Err("the number of rows changed since they were checked".into());
    }
    let added = match check_column(&mut w, column, target) {
        Ok(None) => false,
        Ok(Some(new)) => {
            w.add_column(&new).map_err(ms_err)?;
            w.flush().map_err(ms_err)?;
            true
        }
        Err(e) => {
            w.discard().map_err(ms_err)?;
            return Err(e);
        }
    };
    let Target {
        band,
        hands: (a, b),
        rows,
        per_chunk,
        per_block,
        ..
    } = target;
    let (a, b, per_chunk, per_block) = (*a, *b, *per_chunk, *per_block);
    let nchan = band.freq.len();
    let ncorr = band.correlations.len();
    let nrows = w.nrows;
    let shape = [ncorr as i64, nchan as i64];
    let mapped: Vec<usize> = (0..nchan).filter(|&c| pred.map[c].is_some()).collect();
    let mut reads = Vec::new();
    let corr_bytes = ncorr * 8;
    let row_bytes = nchan * corr_bytes;
    let mut scratch_bytes: Vec<u8> = Vec::new();
    // Write rows `from..to`, the selected ones from `vis` (rows `first..` of
    // the block's selection), the others zero (added) or as they are.
    let mut write_span = |w: &mut TableWriter,
                          from: u64,
                          to: u64,
                          block: &[u64],
                          vis: &[Complex<f32>]|
     -> Result<(), String> {
        for step in target.steps((from, to), block, added) {
            let (at, count) = (step.at, step.count);
            let fresh_zero = !step.read;
            let mut read_buf = if fresh_zero {
                scratch_bytes.clear();
                scratch_bytes.resize(count as usize * row_bytes, 0);
                Vec::new()
            } else {
                reads.push(at);
                w.read_column(column, at, count).map_err(ms_err)?.bytes
            };
            let bytes: &mut [u8] = if fresh_zero {
                &mut scratch_bytes
            } else {
                &mut read_buf
            };
            for next in step.first..step.end {
                let r = (block[next] - at) as usize;
                let row = &mut bytes[r * row_bytes..(r + 1) * row_bytes];
                for &c in &mapped {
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
            w.put_column(column, at, count, &shape, bytes)
                .map_err(ms_err)?;
            w.flush().map_err(ms_err)?;
        }
        Ok(())
    };
    let mut cursor = 0u64;
    let mut blocks = 0;
    for block in rows.chunks(per_block) {
        let (lo, hi) = span(block);
        if added && cursor < lo {
            write_span(&mut w, cursor, lo, &[], &[])?;
        }
        let uvw = input::uvw_of(block, per_chunk, |rows| {
            w.read_rows("UVW", rows, None).map_err(ms_err)
        })?;
        let vis = pred.predict(&uvw, &band.freq)?;
        drop(uvw);
        write_span(&mut w, lo, hi, block, &vis)?;
        cursor = hi;
        blocks += 1;
    }
    if added && cursor < nrows {
        write_span(&mut w, cursor, nrows, &[], &[])?;
    }
    w.close().map_err(ms_err)?;
    let written = Written {
        column: column.to_string(),
        added,
        rows_selected: rows.len() as u64,
        rows_total: nrows,
        channels_predicted: mapped.len(),
        blocks,
    };
    Ok((written, reads))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn expansion_matches_both_strided_copies_bit_for_bit() {
        let bits = [
            0,
            0x8000_0000,
            1,
            0x807f_ffff,
            0x7fc1_2345,
            0xff80_0042,
            0x3f80_0000,
        ];
        let value = |j: usize| f32::from_bits(bits[j % bits.len()]);
        let src: Vec<_> = (0..35)
            .map(|j| Complex::new(value(j), value(j / 5)))
            .collect();
        for threads in [1, 16] {
            let pool = rayon::ThreadPoolBuilder::new()
                .num_threads(threads)
                .build()
                .unwrap();
            for rows in [0, 1, 2, 7] {
                let vis = &src[..rows * 5];
                for a in 0..4 {
                    for b in (0..4).filter(|&b| b != a) {
                        let mut expected = vec![Complex::default(); 4 * vis.len()];
                        for h in [a, b] {
                            for (j, &v) in vis.iter().enumerate() {
                                expected[4 * j + h] = v;
                            }
                        }
                        let mut got = vec![Complex::new(-1.0, -1.0); expected.len()];
                        pool.install(|| expand_stokes_i(vis, &mut got, 5, a, b));
                        for (x, y) in got.iter().zip(expected) {
                            assert_eq!(x.re.to_bits(), y.re.to_bits());
                            assert_eq!(x.im.to_bits(), y.im.to_bits());
                        }
                    }
                }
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
