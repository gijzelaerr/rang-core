// SPDX-License-Identifier: GPL-3.0-or-later
//! Measurement Set input of gemclean: Stokes I visibilities, WSClean's
//! imaging weights and the field and band metadata, through the core's own
//! read-only reader ([`crate::ms`]).
//!
//! Copyright (C) 2026 Gijs Molenaar. Licensed under the GNU General Public
//! License, version 3 or (at your option) any later version; see `LICENSE`.
//! `stokes_cell` follows schaapcommon b553fd25 `reordering.cc`
//! (`ExtractData`, `ExtractWeights`; Copyright (C) 2024 ASTRON,
//! GPL-3.0-or-later): notices in THIRD-PARTY-NOTICES.txt.
//!
//! The rules follow `examples/clean_certified_export.py`, which reproduces
//! WSClean 3.7's visibility count and weight sum (`WSCNVIS`, `WSCIMGWG`) on
//! the LUNO slice: rows of the selected field and data description that are
//! cross-correlations; Stokes I as WSClean's `-pol I` forms it
//! (`I = ½(XX + YY)`, weight `min(4 w_XX, 4 w_YY)`, zero when a hand is
//! flagged or not finite; [`crate::weights::stokes_i_from_linear`]); the
//! imaging weights on the padded grid (padding 1.2, rank filter 3 over 16
//! cells, WSClean's defaults); the gridding weight is the Stokes I weight
//! times the imaging weight, zero on `FLAG_ROW` rows, which are also left out of
//! the weight grid (the MS definition and CASA's; WSClean 3.7 never reads
//! FLAG_ROW and grids such rows by FLAG alone, research/ts-p1.md 14.1, so the
//! two differ only on rows whose FLAG_ROW is set and whose cells are not
//! flagged). Wavelengths are `c / f` in double precision
//! (WSClean divides in `long double`; a rare last-bit difference can move a
//! sample by one weight cell).

use super::stokes::{self, Pol};
use crate::cal::apply::{Direction, PreparedJones};
use crate::ms::{ColumnData, DataType, Table};
use crate::weights::{
    GridOptions, UvTapers, WeightClass, WeightSettings, imaging_weights_tapered, padded_size,
};
use rayon::prelude::*;
use rustfft::num_complex::Complex;
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicU64, Ordering};
use std::sync::{Arc, Mutex};

pub const SPEED_OF_LIGHT: f64 = 299_792_458.0;

/// Which rows and column to image.
#[derive(Clone, Debug)]
pub struct Selection {
    pub data_column: String,
    pub field: i32,
    pub data_desc: i32,
    /// Rows read per chunk.
    pub chunk_rows: u64,
    /// The polarisation formed from the correlations (task G9; Stokes I by
    /// default, the rule above).
    pub polarization: Pol,
    /// Only rows of these scans (empty: every scan; task W6).
    pub scans: Vec<i32>,
    /// Every correlation weighs 1, in place of WEIGHT_SPECTRUM or WEIGHT;
    /// flags still apply (task W6, `data.weights: uniform`).
    pub unit_weights: bool,
    /// WSClean's `-minuvw-m` and `-maxuvw-m`: only rows whose `|uvw|`
    /// (three-dimensional, metres) is at least the first and at most the
    /// second; zero is off (task G4, `MSSelection::IsSelected`).
    pub min_uvw_m: f64,
    pub max_uvw_m: f64,
    /// `-apply-diagonal-gains` (P9's apply half, research/p9-selfcal-io.md
    /// section 6): every selected row is corrected by these gains as it is
    /// read, before Stokes I is formed.
    pub gains: Option<Arc<RowGains>>,
}

/// A self-calibration round's diagonal gains as the pipeline's apply passes
/// them to the kernel (`snel.cal_selfcal.apply`), read from the sidecar the
/// pipeline writes (`snel.cal_selfcal.write_row_gains`): the time bin of
/// every MS row (-1 for a row the solution does not cover), the frequency
/// bin of every channel, and the prepared per-solution matrices.
pub struct RowGains {
    pub path: PathBuf,
    pub row_bin: Vec<i32>,
    pub freq_bin: Vec<u32>,
    pub jones: PreparedJones,
}

impl std::fmt::Debug for RowGains {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        write!(f, "RowGains({})", self.path.display())
    }
}

/// The sidecar's first eight bytes.
pub const ROW_GAINS_MAGIC: &[u8; 8] = b"RANGDGN1";

/// Read a row-gains sidecar: the magic, then little-endian `u64` rows,
/// channels, time bins, frequency bins and antennas, `i32` time bin per row,
/// `u32` frequency bin per channel, `f64` interleaved complex128 gains
/// `(t, f, ant, 2, 2)` and `u8` valid `(t, f, ant)`.
pub fn read_row_gains(path: &Path) -> Result<RowGains, String> {
    let bytes = std::fs::read(path).map_err(|e| format!("{}: {e}", path.display()))?;
    let bad = |what: &str| format!("{}: not a row-gains file ({what})", path.display());
    if bytes.len() < 48 || &bytes[..8] != ROW_GAINS_MAGIC {
        return Err(bad("magic"));
    }
    let word =
        |k: usize| u64::from_le_bytes(bytes[8 + 8 * k..16 + 8 * k].try_into().unwrap()) as usize;
    let (nrows, nchan, nt, nf, nant) = (word(0), word(1), word(2), word(3), word(4));
    let nsol = nt * nf * nant;
    let sizes = [4 * nrows, 4 * nchan, 64 * nsol, nsol];
    if bytes.len() != 48 + sizes.iter().sum::<usize>() {
        return Err(bad("size"));
    }
    let mut at = 48;
    let mut take = |n: usize| {
        let s = &bytes[at..at + n];
        at += n;
        s
    };
    let row_bin: Vec<i32> = take(sizes[0])
        .as_chunks::<4>()
        .0
        .iter()
        .map(|b| i32::from_le_bytes(*b))
        .collect();
    let freq_bin: Vec<u32> = take(sizes[1])
        .as_chunks::<4>()
        .0
        .iter()
        .map(|b| u32::from_le_bytes(*b))
        .collect();
    let gains: Vec<f64> = take(sizes[2])
        .as_chunks::<8>()
        .0
        .iter()
        .map(|b| f64::from_le_bytes(*b))
        .collect();
    let valid = take(sizes[3]).to_vec();
    if row_bin.iter().any(|&b| b >= nt as i32) || freq_bin.iter().any(|&b| b as usize >= nf) {
        return Err(bad("a bin out of range"));
    }
    let jones = PreparedJones::new(nt, nf, nant, &gains, &valid, Direction::Correct)?;
    Ok(RowGains {
        path: path.to_path_buf(),
        row_bin,
        freq_bin,
        jones,
    })
}

/// Correct the selected rows (`keep`) of a chunk read from `start` in place
/// by `g`: `data` interleaved complex64 `(row, chan, 4)`.
fn apply_row_gains(
    g: &RowGains,
    main: &Main,
    start: u64,
    keep: &[bool],
    nchan: usize,
    ncorr: usize,
    data: &mut [f32],
) -> Result<(), String> {
    if ncorr != 4 {
        return err(format!(
            "-apply-diagonal-gains needs four correlations, the MS has {ncorr}"
        ));
    }
    if g.freq_bin.len() != nchan {
        return err(format!(
            "{}: {} channels, the MS has {nchan}",
            g.path.display(),
            g.freq_bin.len()
        ));
    }
    let count = keep.len() as u64;
    let ant1 = ints(&main.read("ANTENNA1", start, count)?, "ANTENNA1")?;
    let ant2 = ints(&main.read("ANTENNA2", start, count)?, "ANTENNA2")?;
    for (i, &k) in keep.iter().enumerate() {
        if !k {
            continue;
        }
        let row = start as usize + i;
        if g.row_bin.get(row).is_none_or(|&b| b < 0) {
            return err(format!(
                "{}: row {row} is selected but has no gain",
                g.path.display()
            ));
        }
        if ant1[i] < 0
            || ant2[i] < 0
            || ant1[i] as usize >= g.jones.nant
            || ant2[i] as usize >= g.jones.nant
        {
            return err(format!(
                "row {row}: an antenna index is not below {}",
                g.jones.nant
            ));
        }
    }
    data.par_chunks_mut(8 * nchan)
        .enumerate()
        .filter(|(i, _)| keep[*i])
        .for_each(|(i, d)| {
            let tb = g.row_bin[start as usize + i] as usize;
            g.jones
                .apply_row(tb, &g.freq_bin, ant1[i] as usize, ant2[i] as usize, d);
        });
    Ok(())
}

impl Default for Selection {
    fn default() -> Selection {
        Selection {
            data_column: "DATA".into(),
            field: 0,
            data_desc: 0,
            chunk_rows: 20_000,
            polarization: Pol::I,
            scans: Vec::new(),
            unit_weights: false,
            min_uvw_m: 0.0,
            max_uvw_m: 0.0,
            gains: None,
        }
    }
}

/// The selected rows as Stokes I, `rows × nchan` in row order. The
/// visibilities are single precision, as formed from the column (which is read
/// in single precision); a user widens them exactly to `f64`.
#[derive(Clone, Debug)]
pub struct StokesI {
    pub uvw: Vec<f64>,
    pub freq: Vec<f64>,
    pub vis: Vec<Complex<f32>>,
    pub weight: Vec<f32>,
    pub flag_row: Vec<bool>,
    /// Phase centre (RA, Dec) in radians.
    pub phase_dir: (f64, f64),
    pub rows_total: u64,
    pub correlations: Vec<i32>,
    /// `WEIGHT_SPECTRUM` (true) or `WEIGHT` broadcast over channels.
    pub weight_spectrum: bool,
    /// The non-finite values the read met in the selected rows (issue #381).
    pub nonfinite: NonFinite,
}

/// The non-finite values a read met in the selected rows (issue #381):
/// rows whose UVW is not finite (flagged: FLAG_ROW set, weights 0, uvw 0),
/// unflagged DATA cells that are not finite (weight 0, as WSClean's
/// `ExtractWeights`) and unflagged weights that are not finite (weight 0;
/// WSClean multiplies them unchecked). Cells of the flagged rows are not
/// counted.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct NonFinite {
    pub uvw_rows: u64,
    pub data_cells: u64,
    pub weight_cells: u64,
}

impl NonFinite {
    pub fn any(&self) -> bool {
        self.uvw_rows + self.data_cells + self.weight_cells > 0
    }
}

/// The warning for a read of `path` that met non-finite values, if any.
pub fn nonfinite_warning(path: &Path, n: &NonFinite) -> Option<String> {
    n.any().then(|| {
        format!(
            "{}: {} rows with non-finite UVW flagged, {} unflagged DATA cells and {} \
             unflagged weights that are not finite weighted 0 (issue #381)",
            path.display(),
            n.uvw_rows,
            n.data_cells,
            n.weight_cells
        )
    })
}

impl StokesI {
    pub fn rows(&self) -> usize {
        self.flag_row.len()
    }

    /// The visibilities widened to `f64` (exact), as a new vector.
    pub fn vis_f64(&self) -> Vec<Complex<f64>> {
        self.vis
            .iter()
            .map(|v| Complex::new(f64::from(v.re), f64::from(v.im)))
            .collect()
    }
}

/// Issue #383 (research/clean-stability-383.md): a research-only
/// perturbation of the visibilities as they are read, every value times
/// `1 + a u` with u uniform in the complex unit square, from a hash of the
/// seed, the row number and the cell, so it does not depend on chunking or
/// threads. Set by `SNEL_GEMCLEAN_PERTURB=SEED,A`; unset, nothing changes.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Perturbation {
    pub seed: u64,
    pub amplitude: f64,
}

/// splitmix64's finaliser.
fn mix(mut z: u64) -> u64 {
    z = z.wrapping_add(0x9E37_79B9_7F4A_7C15);
    z = (z ^ (z >> 30)).wrapping_mul(0xBF58_476D_1CE4_E5B9);
    z = (z ^ (z >> 27)).wrapping_mul(0x94D0_49BB_1331_11EB);
    z ^ (z >> 31)
}

/// A uniform value in [-1, 1) from a 64-bit hash.
fn unit(h: u64) -> f64 {
    (h >> 11) as f64 / (1u64 << 52) as f64 - 1.0
}

impl Perturbation {
    /// `SEED,A` with A finite and at least 0.
    pub fn parse(text: &str) -> Result<Perturbation, String> {
        let bad = || format!("SNEL_GEMCLEAN_PERTURB={text:?}: expected SEED,AMPLITUDE");
        let (seed, amplitude) = text.split_once(',').ok_or_else(bad)?;
        let seed = seed.trim().parse::<u64>().map_err(|_| bad())?;
        let amplitude = amplitude.trim().parse::<f64>().map_err(|_| bad())?;
        if !(amplitude.is_finite() && amplitude >= 0.0) {
            return Err(bad());
        }
        Ok(Perturbation { seed, amplitude })
    }

    /// The factor for one complex cell: (1 + a ur, a ui).
    pub fn factor(&self, row: u64, cell: u64) -> (f64, f64) {
        let h = mix(mix(self.seed ^ mix(row)) ^ cell);
        (
            1.0 + self.amplitude * unit(h),
            self.amplitude * unit(mix(h)),
        )
    }

    /// Multiply the interleaved complex `data` of rows `start..` (`cells`
    /// complex values per row) by their factors, in f64, rounded to f32.
    pub fn apply(&self, data: &mut [f32], start: u64, cells: usize) {
        for (r, row) in data.chunks_mut(2 * cells).enumerate() {
            for (c, v) in row.as_chunks_mut::<2>().0.iter_mut().enumerate() {
                let (fr, fi) = self.factor(start + r as u64, c as u64);
                let (re, im) = (v[0] as f64, v[1] as f64);
                v[0] = (re * fr - im * fi) as f32;
                v[1] = (re * fi + im * fr) as f32;
            }
        }
    }
}

/// The perturbation from `SNEL_GEMCLEAN_PERTURB`, read once; a malformed
/// value panics with the reason (a research switch, not a user input).
pub fn perturbation() -> Option<Perturbation> {
    static P: std::sync::OnceLock<Option<Perturbation>> = std::sync::OnceLock::new();
    *P.get_or_init(|| {
        let text = crate::legacy::var("SNEL_GEMCLEAN_PERTURB").ok()?;
        let p = Perturbation::parse(&text).unwrap_or_else(|e| panic!("{e}"));
        eprintln!(
            "gemclean: visibilities perturbed by 1 + {} u, seed {} (SNEL_GEMCLEAN_PERTURB, issue #383)",
            p.amplitude, p.seed
        );
        Some(p)
    })
}

fn err<T>(e: impl std::fmt::Display) -> Result<T, String> {
    Err(e.to_string())
}

fn expect(data: &ColumnData, dtype: DataType, name: &str) -> Result<(), String> {
    if data.dtype != Some(dtype) {
        return err(format!(
            "{name}: expected {dtype:?}, found {:?}",
            data.dtype
        ));
    }
    Ok(())
}

fn ints(data: &ColumnData, name: &str) -> Result<Vec<i32>, String> {
    expect(data, DataType::Int, name)?;
    Ok(data
        .bytes
        .as_chunks::<4>()
        .0
        .iter()
        .map(|b| i32::from_ne_bytes(*b))
        .collect())
}

fn doubles(data: &ColumnData, name: &str) -> Result<Vec<f64>, String> {
    expect(data, DataType::Double, name)?;
    Ok(data
        .bytes
        .as_chunks::<8>()
        .0
        .iter()
        .map(|b| f64::from_ne_bytes(*b))
        .collect())
}

fn floats(data: &ColumnData, name: &str) -> Result<Vec<f32>, String> {
    expect(data, DataType::Float, name)?;
    Ok(data
        .bytes
        .as_chunks::<4>()
        .0
        .iter()
        .map(|b| f32::from_ne_bytes(*b))
        .collect())
}

/// The column's bytes, taken, not copied (issue #464).
fn bools(data: ColumnData, name: &str) -> Result<Vec<u8>, String> {
    expect(&data, DataType::Bool, name)?;
    Ok(data.bytes)
}

/// A chunk's `f32` cells (issue #464): the column's own bytes read as `f32`
/// when they are aligned for it, otherwise a converted copy. Converting
/// always held each chunk's DATA (and WEIGHT_SPECTRUM) bytes and their `f32`
/// copy at once. The values are the bits `f32::from_ne_bytes` gives.
enum F32Cells {
    Raw(Vec<u8>),
    Owned(Vec<f32>),
}

impl F32Cells {
    fn new(bytes: Vec<u8>) -> F32Cells {
        if bytes.len().is_multiple_of(4)
            && bytes.as_ptr().align_offset(std::mem::align_of::<f32>()) == 0
        {
            F32Cells::Raw(bytes)
        } else {
            F32Cells::Owned(
                bytes
                    .as_chunks::<4>()
                    .0
                    .iter()
                    .map(|b| f32::from_ne_bytes(*b))
                    .collect(),
            )
        }
    }
}

impl std::ops::Deref for F32Cells {
    type Target = [f32];
    fn deref(&self) -> &[f32] {
        match self {
            // SAFETY: `new` keeps only bytes aligned for `f32` and a
            // multiple of four long, and every bit pattern is an `f32`.
            F32Cells::Raw(b) => unsafe {
                std::slice::from_raw_parts(b.as_ptr().cast::<f32>(), b.len() / 4)
            },
            F32Cells::Owned(v) => v,
        }
    }
}

impl std::ops::DerefMut for F32Cells {
    fn deref_mut(&mut self) -> &mut [f32] {
        match self {
            // SAFETY: as in `deref`; the bytes are borrowed mutably.
            F32Cells::Raw(b) => unsafe {
                std::slice::from_raw_parts_mut(b.as_mut_ptr().cast::<f32>(), b.len() / 4)
            },
            F32Cells::Owned(v) => v,
        }
    }
}

/// A Float column's cells as [`F32Cells`].
fn float_cells(data: ColumnData, name: &str) -> Result<F32Cells, String> {
    expect(&data, DataType::Float, name)?;
    Ok(F32Cells::new(data.bytes))
}

/// Complex values as interleaved `f32` pairs (DComplex is rounded to float,
/// as WSClean reads the data column in single precision); Complex cells
/// without a copy ([`F32Cells`]).
fn complex_f32(data: ColumnData, name: &str) -> Result<F32Cells, String> {
    match data.dtype {
        Some(DataType::Complex) => Ok(F32Cells::new(data.bytes)),
        Some(DataType::DComplex) => Ok(F32Cells::Owned(
            data.bytes
                .as_chunks::<8>()
                .0
                .iter()
                .map(|b| f64::from_ne_bytes(*b) as f32)
                .collect(),
        )),
        other => err(format!(
            "{name}: expected a complex column, found {other:?}"
        )),
    }
}

fn read(table: &Table, name: &str, start: u64, count: u64) -> Result<ColumnData, String> {
    table
        .read_column(name, start, count)
        .map_err(|e| format!("{}: {e}", table.path.display()))
}

fn first_cell(table: &Table, name: &str) -> Result<Option<ColumnData>, String> {
    if !table
        .cell_defined(name, 0)
        .map_err(|e| format!("{}: {name}: {e}", table.path.display()))?
    {
        return Ok(None);
    }
    read(table, name, 0, 1).map(Some)
}

/// `CHAN_FREQ`, `CHAN_WIDTH` and `CORR_TYPE` of a source's data description.
pub type SourceBand = (Vec<f64>, Vec<f64>, Vec<i32>);

/// `CHAN_FREQ`, `CORR_TYPE` and the phase centre of a selection.
type Spectral = (Vec<f64>, Vec<i32>, (f64, f64));

/// GeMClean's input from something other than an MS (research/msv4-image.md):
/// a main table of rows and the band, as the MS's main table and its
/// DATA_DESCRIPTION, SPECTRAL_WINDOW, POLARIZATION and FIELD subtables give
/// them. The reads, the row mask, the chunk loop and the Stokes arithmetic
/// below are the same code for both.
pub trait RowSource: Send + Sync {
    /// Rows of the main table.
    fn nrows(&self) -> Result<u64, String>;
    /// Whether the main table has a column `name`.
    fn has_column(&self, name: &str) -> bool;
    /// Check a substitution on every physical MS, even a member where
    /// the planned column does not exist yet.
    fn check_fallback(&self, _name: &str) -> Result<(), String> {
        Ok(())
    }
    /// Rows `start..start + count` of column `name`, cells in row order as
    /// [`Table::read_column`] returns them.
    fn read(&self, name: &str, start: u64, count: u64) -> Result<ColumnData, String>;
    /// Row zero of a declared column. Only an undefined cell gives None.
    fn first_cell(&self, name: &str) -> Result<Option<ColumnData>, String> {
        self.read(name, 0, 1).map(Some)
    }
    /// `CHAN_FREQ`, `CHAN_WIDTH` and `CORR_TYPE` of data description `ddid`.
    fn band(&self, ddid: i32) -> Result<SourceBand, String>;
    /// Rows of the FIELD table.
    fn nfields(&self) -> Result<u64, String>;
    /// The first two values of `PHASE_DIR` of `field`, radians.
    fn phase_dir(&self, field: i32) -> Result<(f64, f64), String>;
    /// An MS whose subtables give the FITS header's observation cards
    /// ([`observation_info`]); None for a source without one.
    fn info_path(&self) -> Option<PathBuf> {
        None
    }
}

/// Issue #135: several Measurement Sets read as one, their main tables
/// concatenated in the order given (WSClean's list of MSs). Their bands
/// (CHAN_FREQ, CHAN_WIDTH, CORR_TYPE of the data description) and the
/// imaged field's PHASE_DIR must be equal; the images are then those of the
/// same rows concatenated into one MS.
pub struct ConcatSource {
    paths: Vec<PathBuf>,
    tables: Vec<Table>,
    /// First row of each MS in the concatenation, and the total at the end.
    starts: Vec<u64>,
}

impl ConcatSource {
    pub fn open(paths: &[PathBuf]) -> Result<ConcatSource, String> {
        let mut tables = Vec::with_capacity(paths.len());
        let mut starts = vec![0u64];
        for p in paths {
            let t = Table::open(p).map_err(|e| format!("{}: {e}", p.display()))?;
            starts.push(starts.last().unwrap() + t.nrows);
            tables.push(t);
        }
        if tables.is_empty() {
            return err("no Measurement Set given");
        }
        Ok(ConcatSource {
            paths: paths.to_vec(),
            tables,
            starts,
        })
    }

    /// The member whose mark blocks fallback, in the same order as check_fallback.
    pub(super) fn first_pending(&self, name: &str) -> Option<(&Path, &crate::ms_pending::Attempt)> {
        self.tables
            .iter()
            .find_map(|t| Some((t.path.as_path(), t.pending()?.attempt(name)?)))
    }

    /// `CHAN_FREQ`, `CHAN_WIDTH` and `CORR_TYPE` of one MS's data description.
    fn ms_band(path: &Path, ddid: i32) -> Result<SourceBand, String> {
        let (spw, pol) = match Table::open(path.join("DATA_DESCRIPTION")) {
            Ok(dd) if dd.nrows > ddid as u64 => {
                let row = ddid as u64;
                (
                    ints(
                        &read(&dd, "SPECTRAL_WINDOW_ID", row, 1)?,
                        "SPECTRAL_WINDOW_ID",
                    )?[0],
                    ints(&read(&dd, "POLARIZATION_ID", row, 1)?, "POLARIZATION_ID")?[0],
                )
            }
            _ => (ddid, 0),
        };
        let spw_table = Table::open(path.join("SPECTRAL_WINDOW"))
            .map_err(|e| format!("{}: {e}", path.display()))?;
        let freq = doubles(&read(&spw_table, "CHAN_FREQ", spw as u64, 1)?, "CHAN_FREQ")?;
        let width = doubles(
            &read(&spw_table, "CHAN_WIDTH", spw as u64, 1)?,
            "CHAN_WIDTH",
        )?;
        let pol_table = Table::open(path.join("POLARIZATION"))
            .map_err(|e| format!("{}: {e}", path.display()))?;
        let corr = ints(&read(&pol_table, "CORR_TYPE", pol as u64, 1)?, "CORR_TYPE")?;
        Ok((freq, width, corr))
    }

    fn ms_phase_dir(path: &Path, field: i32) -> Result<(f64, f64), String> {
        let t = Table::open(path.join("FIELD")).map_err(|e| format!("{}: {e}", path.display()))?;
        if field < 0 || field as u64 >= t.nrows {
            return err(format!(
                "{}: field {field} does not exist ({} fields)",
                path.display(),
                t.nrows
            ));
        }
        let dir = doubles(&read(&t, "PHASE_DIR", field as u64, 1)?, "PHASE_DIR")?;
        if dir.len() < 2 {
            return err("PHASE_DIR has fewer than two values");
        }
        Ok((dir[0], dir[1]))
    }
}

impl RowSource for ConcatSource {
    fn nrows(&self) -> Result<u64, String> {
        Ok(*self.starts.last().unwrap())
    }

    fn has_column(&self, name: &str) -> bool {
        self.tables.iter().all(|t| t.column(name).is_ok())
    }

    fn check_fallback(&self, name: &str) -> Result<(), String> {
        self.tables
            .iter()
            .try_for_each(|t| t.check_fallback(name).map_err(|e| e.0))
    }

    fn first_cell(&self, name: &str) -> Result<Option<ColumnData>, String> {
        match self.tables.iter().find(|t| t.nrows > 0) {
            Some(t) => first_cell(t, name),
            None => Ok(None),
        }
    }

    fn read(&self, name: &str, start: u64, count: u64) -> Result<ColumnData, String> {
        let end = start + count;
        let mut out: Option<ColumnData> = None;
        for (k, t) in self.tables.iter().enumerate() {
            let (s0, s1) = (self.starts[k], self.starts[k + 1]);
            let (a, b) = (start.max(s0), end.min(s1));
            if a >= b {
                continue;
            }
            let part = read(t, name, a - s0, b - a)?;
            match &mut out {
                None => out = Some(part),
                Some(o) => {
                    if o.dtype != part.dtype || o.shape != part.shape {
                        return err(format!(
                            "{name}: {} differs from the first MS in type or cell shape",
                            self.paths[k].display()
                        ));
                    }
                    o.nrows += part.nrows;
                    o.bytes.extend_from_slice(&part.bytes);
                    o.strings.extend(part.strings);
                }
            }
        }
        match out {
            Some(o) if o.nrows == count => Ok(o),
            _ => err(format!(
                "{name}: rows {start}..{end} are outside the {} concatenated rows",
                self.starts.last().unwrap()
            )),
        }
    }

    fn band(&self, ddid: i32) -> Result<SourceBand, String> {
        let first = Self::ms_band(&self.paths[0], ddid)?;
        for p in &self.paths[1..] {
            if Self::ms_band(p, ddid)? != first {
                return err(format!(
                    "{} and {}: data description {ddid} differs in CHAN_FREQ, CHAN_WIDTH or \
                     CORR_TYPE; several Measurement Sets must share the band (issue #135)",
                    self.paths[0].display(),
                    p.display()
                ));
            }
        }
        Ok(first)
    }

    fn nfields(&self) -> Result<u64, String> {
        let mut n = u64::MAX;
        for p in &self.paths {
            let t = Table::open(p.join("FIELD")).map_err(|e| format!("{}: {e}", p.display()))?;
            n = n.min(t.nrows);
        }
        Ok(n)
    }

    fn phase_dir(&self, field: i32) -> Result<(f64, f64), String> {
        let first = Self::ms_phase_dir(&self.paths[0], field)?;
        for p in &self.paths[1..] {
            if Self::ms_phase_dir(p, field)? != first {
                return err(format!(
                    "{} and {}: field {field} has another PHASE_DIR; several Measurement Sets \
                     must share the phase centre (issue #135)",
                    self.paths[0].display(),
                    p.display()
                ));
            }
        }
        Ok(first)
    }

    fn info_path(&self) -> Option<PathBuf> {
        Some(self.paths[0].clone())
    }
}

type Registered = Vec<(PathBuf, Arc<dyn RowSource>)>;

static SOURCES: Mutex<Registered> = Mutex::new(Vec::new());

/// Read `path` through `source` until the guard is dropped (the extension's
/// `gemclean_main_source`, research/msv4-image.md). Every function of this
/// module given `path` then reads the source, not the file system.
pub fn register_source(path: &Path, source: Arc<dyn RowSource>) -> SourceGuard {
    let mut all = SOURCES.lock().unwrap_or_else(|e| e.into_inner());
    all.retain(|(p, _)| p != path);
    all.push((path.to_path_buf(), source));
    SourceGuard(path.to_path_buf())
}

/// Removes its path's registration when dropped.
pub struct SourceGuard(PathBuf);

impl Drop for SourceGuard {
    fn drop(&mut self) {
        let mut all = SOURCES.lock().unwrap_or_else(|e| e.into_inner());
        all.retain(|(p, _)| p != &self.0);
    }
}

fn source_for(path: &Path) -> Option<Arc<dyn RowSource>> {
    let all = SOURCES.lock().unwrap_or_else(|e| e.into_inner());
    all.iter().find(|(p, _)| p == path).map(|(_, s)| s.clone())
}

/// True when `path` is read through a registered source.
pub fn is_source(path: &Path) -> bool {
    source_for(path).is_some()
}

/// The main table of an input: an MS's, or a source's.
enum Opened {
    Table(Table),
    Source(Arc<dyn RowSource>, u64),
}

/// [`Opened`] borrowed, as the reads take it.
enum Main<'a> {
    Table(&'a Table),
    Source(&'a dyn RowSource, u64),
}

impl Opened {
    fn open(path: &Path) -> Result<Opened, String> {
        match source_for(path) {
            Some(s) => {
                let n = s.nrows()?;
                Ok(Opened::Source(s, n))
            }
            None => Table::open(path)
                .map(Opened::Table)
                .map_err(|e| format!("{}: {e}", path.display())),
        }
    }

    fn main(&self) -> Main<'_> {
        match self {
            Opened::Table(t) => Main::Table(t),
            Opened::Source(s, n) => Main::Source(s.as_ref(), *n),
        }
    }
}

impl Main<'_> {
    fn nrows(&self) -> u64 {
        match self {
            Main::Table(t) => t.nrows,
            Main::Source(_, n) => *n,
        }
    }

    fn check_fallback(&self, name: &str) -> Result<(), String> {
        match self {
            Main::Table(t) => t.check_fallback(name).map_err(|e| e.0),
            Main::Source(s, _) => s.check_fallback(name),
        }
    }

    fn has(&self, name: &str) -> bool {
        match self {
            Main::Table(t) => t.column(name).is_ok(),
            Main::Source(s, _) => s.has_column(name),
        }
    }

    fn read(&self, name: &str, start: u64, count: u64) -> Result<ColumnData, String> {
        match self {
            Main::Table(t) => read(t, name, start, count),
            Main::Source(s, _) => s.read(name, start, count),
        }
    }

    /// The given rows and no others, of a table.
    fn read_rows(&self, name: &str, rows: &[u64]) -> Result<ColumnData, String> {
        match self {
            Main::Table(t) => t.read_rows(name, rows, None).map_err(|e| e.to_string()),
            Main::Source(..) => Err(format!("{name}: rows are read from tables only")),
        }
    }
}

/// Whether MAIN has `name`. A pending mark blocks both choosing the column
/// and falling back when it has not yet been created.
pub fn has_column(path: &Path, name: &str) -> Result<bool, String> {
    let opened = Opened::open(path)?;
    let main = opened.main();
    main.check_fallback(name)?;
    Ok(main.has(name))
}

/// The rows of the input's main table, or None when it cannot be opened.
pub fn rows_total(path: &Path) -> Option<u64> {
    match source_for(path) {
        Some(s) => s.nrows().ok(),
        None => Table::open(path).ok().map(|t| t.nrows),
    }
}

/// What WSClean's FITS writer takes from the MS for the header: the
/// telescope and observer of `OBSERVATION` row 0, the field's `NAME`, the
/// main table's first `TIME` (MJD seconds; WSClean 3.7's `DATE-OBS` is this
/// row's time whatever field is imaged, checked on dev-smoke's field 3) and
/// the frame of `PHASE_DIR`. Each is `None` when the
/// input does not give it; a store read through the extension gives the time
/// only.
#[derive(Clone, Debug, Default, PartialEq)]
pub struct ObservationInfo {
    pub telescope: Option<String>,
    pub observer: Option<String>,
    pub object: Option<String>,
    pub start_time: Option<f64>,
    /// `RADESYS`: `ICRS` for an ICRS `PHASE_DIR`, `FK5` for J2000.
    pub radesys: Option<&'static str>,
    /// `SPECSYS` of the spectral window's `MEAS_FREQ_REF` (issue #525), or
    /// None when it is missing or has no FITS name.
    pub specsys: Option<&'static str>,
}

/// The FITS `SPECSYS` (WCS paper III) of a casacore `MFrequency` code, the
/// value of `SPECTRAL_WINDOW::MEAS_FREQ_REF` (issue #525): REST, LSRK,
/// LSRD, BARY, GEO, TOPO, GALACTO, LGROUP, CMB. REST (0) and codes past
/// CMB have no FITS frame.
pub fn specsys_of(code: i32) -> Option<&'static str> {
    match code {
        1 => Some("LSRK"),
        2 => Some("LSRD"),
        3 => Some("BARYCENT"),
        4 => Some("GEOCENTR"),
        5 => Some("TOPOCENT"),
        6 => Some("GALACTOC"),
        7 => Some("LOCALGRP"),
        8 => Some("CMBDIPOL"),
        _ => None,
    }
}

/// The [`ObservationInfo`] of field `field` of the input at `path`. Never
/// fails: a missing table, column or row leaves its entry `None`.
/// `data_desc`: the data description whose spectral window gives `specsys`.
pub fn observation_info(path: &Path, field: i32, data_desc: i32) -> ObservationInfo {
    let first_time = |data: Result<ColumnData, String>| {
        data.ok()
            .and_then(|d| doubles(&d, "TIME").ok())
            .and_then(|t| t.first().copied())
            .filter(|t| t.is_finite() && *t > 0.0)
    };
    if let Some(s) = source_for(path) {
        if let Some(first) = s.info_path() {
            return observation_info(&first, field, data_desc);
        }
        return ObservationInfo {
            start_time: first_time(s.read("TIME", 0, 1)),
            ..ObservationInfo::default()
        };
    }
    let string = |table: &str, column: &str, row: i64| -> Option<String> {
        let t = Table::open(path.join(table)).ok()?;
        if row < 0 || row as u64 >= t.nrows {
            return None;
        }
        let s = t.read_column(column, row as u64, 1).ok()?.strings;
        let s = s.first()?.trim().to_string();
        (!s.is_empty()).then_some(s)
    };
    // The reader skips column keywords, so the frame is looked up in FIELD's
    // table.dat, where MEASINFO's Ref of the direction columns is a plain
    // string.
    let radesys = std::fs::read(path.join("FIELD").join("table.dat"))
        .ok()
        .and_then(|b| {
            let has = |s: &[u8]| b.windows(s.len()).any(|w| w == s);
            if has(b"ICRS") {
                Some("ICRS")
            } else if has(b"J2000") {
                Some("FK5")
            } else {
                None
            }
        });
    let int = |table: &str, column: &str, row: i64| -> Option<i32> {
        let t = Table::open(path.join(table)).ok()?;
        if row < 0 || row as u64 >= t.nrows {
            return None;
        }
        ints(&t.read_column(column, row as u64, 1).ok()?, column)
            .ok()?
            .first()
            .copied()
    };
    let spw = int("DATA_DESCRIPTION", "SPECTRAL_WINDOW_ID", data_desc as i64).unwrap_or(data_desc);
    let specsys = int("SPECTRAL_WINDOW", "MEAS_FREQ_REF", spw as i64).and_then(specsys_of);
    ObservationInfo {
        telescope: string("OBSERVATION", "TELESCOPE_NAME", 0),
        observer: string("OBSERVATION", "OBSERVER", 0),
        object: string("FIELD", "NAME", field as i64),
        start_time: first_time(
            Table::open(path)
                .map_err(|e| e.to_string())
                .and_then(|t| read(&t, "TIME", 0, 1)),
        ),
        radesys,
        specsys,
    }
}

/// `CHAN_FREQ`, `CORR_TYPE` and the field's `PHASE_DIR` of a selection: from
/// the MS's subtables, or from the source.
fn spectral(path: &Path, main: &Main, sel: &Selection) -> Result<Spectral, String> {
    if let Main::Source(s, _) = main {
        let (freq, _, correlations) = s.band(sel.data_desc)?;
        let nfields = s.nfields()?;
        if sel.field < 0 || sel.field as u64 >= nfields {
            return err(format!(
                "field {} does not exist ({} fields)",
                sel.field, nfields
            ));
        }
        let dir = s.phase_dir(sel.field)?;
        return Ok((freq, correlations, dir));
    }
    // Data description -> spectral window and polarisation.
    let (spw, pol) = match Table::open(path.join("DATA_DESCRIPTION")) {
        Ok(dd) if dd.nrows > sel.data_desc as u64 => {
            let row = sel.data_desc as u64;
            (
                ints(
                    &read(&dd, "SPECTRAL_WINDOW_ID", row, 1)?,
                    "SPECTRAL_WINDOW_ID",
                )?[0],
                ints(&read(&dd, "POLARIZATION_ID", row, 1)?, "POLARIZATION_ID")?[0],
            )
        }
        _ => (sel.data_desc, 0),
    };
    let spw_table = Table::open(path.join("SPECTRAL_WINDOW")).map_err(|e| e.to_string())?;
    let freq = doubles(&read(&spw_table, "CHAN_FREQ", spw as u64, 1)?, "CHAN_FREQ")?;
    let pol_table = Table::open(path.join("POLARIZATION")).map_err(|e| e.to_string())?;
    let correlations = ints(&read(&pol_table, "CORR_TYPE", pol as u64, 1)?, "CORR_TYPE")?;
    let field_table = Table::open(path.join("FIELD")).map_err(|e| e.to_string())?;
    if sel.field < 0 || sel.field as u64 >= field_table.nrows {
        return err(format!(
            "field {} does not exist ({} fields)",
            sel.field, field_table.nrows
        ));
    }
    let dir = doubles(
        &read(&field_table, "PHASE_DIR", sel.field as u64, 1)?,
        "PHASE_DIR",
    )?;
    if dir.len() < 2 {
        return err("PHASE_DIR has fewer than two values");
    }
    Ok((freq, correlations, (dir[0], dir[1])))
}

/// Indices of the two parallel hands among the correlations (XX and YY, or
/// RR and LL), or one index for a Stokes I column.
fn parallel_hands(corr: &[i32]) -> Result<(usize, usize), String> {
    let find = |codes: &[i32]| corr.iter().position(|c| codes.contains(c));
    if let (Some(a), Some(b)) = (find(&[9, 5]), find(&[12, 8])) {
        return Ok((a, b));
    }
    if let Some(i) = find(&[1]) {
        return Ok((i, i));
    }
    err(format!("no XX/YY, RR/LL or I correlations in {corr:?}"))
}

/// One visibility's Stokes I and weight from its correlations, with the
/// arithmetic of [`crate::weights::stokes_i_from_linear`] (float sums,
/// `std::min` semantics); `a == b` takes a Stokes I correlation as is.
fn stokes_cell(d: &[f32], w: &[f32], f: &[u8], a: usize, b: usize) -> ((f32, f32), f32) {
    let finite = |re: f32, im: f32| re.is_finite() && im.is_finite();
    let (xr, xi, yr, yi) = (d[2 * a], d[2 * a + 1], d[2 * b], d[2 * b + 1]);
    if a == b {
        let ok = f[a] == 0 && finite(xr, xi);
        let v = if finite(xr, xi) { (xr, xi) } else { (0.0, 0.0) };
        return (v, if ok { w[a] } else { 0.0 });
    }
    let re = (yr + xr) * 0.5;
    let im = (yi + xi) * 0.5;
    let v = if finite(re, im) { (re, im) } else { (0.0, 0.0) };
    let mut weight = if f[a] == 0 && finite(xr, xi) {
        w[a] * 4.0
    } else {
        0.0
    };
    weight = if f[b] == 0 && finite(yr, yi) {
        let yy = w[b] * 4.0;
        if yy < weight { yy } else { weight }
    } else {
        0.0
    };
    (v, weight)
}

/// Which of the rows `start..start + count` of `main` the selection takes:
/// the field and data description, cross-correlations only (WSClean's
/// `MSSelection::IsSelected` without its interval), the `|uvw|` limits
/// when given (task G4), and the scans of `sel.scans` when given (snelkat's
/// own, task W6).
pub fn row_mask(
    main: &Table,
    sel: &Selection,
    start: u64,
    count: u64,
) -> Result<Vec<bool>, String> {
    mask_rows(&Main::Table(main), sel, start, count)
}

fn mask_rows(main: &Main, sel: &Selection, start: u64, count: u64) -> Result<Vec<bool>, String> {
    let field = ints(&main.read("FIELD_ID", start, count)?, "FIELD_ID")?;
    let ant1 = ints(&main.read("ANTENNA1", start, count)?, "ANTENNA1")?;
    let ant2 = ints(&main.read("ANTENNA2", start, count)?, "ANTENNA2")?;
    let ddid = ints(&main.read("DATA_DESC_ID", start, count)?, "DATA_DESC_ID")?;
    let scan = if sel.scans.is_empty() {
        Vec::new()
    } else {
        ints(&main.read("SCAN_NUMBER", start, count)?, "SCAN_NUMBER")?
    };
    let cut = sel.min_uvw_m != 0.0 || sel.max_uvw_m != 0.0;
    let uvw = if cut {
        doubles(&main.read("UVW", start, count)?, "UVW")?
    } else {
        Vec::new()
    };
    Ok((0..count as usize)
        .map(|i| {
            field[i] == sel.field
                && ant1[i] != ant2[i]
                && ddid[i] == sel.data_desc
                && (sel.scans.is_empty() || sel.scans.contains(&scan[i]))
                && (!cut || {
                    let (u, v, w) = (uvw[3 * i], uvw[3 * i + 1], uvw[3 * i + 2]);
                    let d = (u * u + v * v + w * w).sqrt();
                    (sel.min_uvw_m == 0.0 || d >= sel.min_uvw_m)
                        && (sel.max_uvw_m == 0.0 || d <= sel.max_uvw_m)
                })
        })
        .collect())
}

/// The band and field of a selection: `CHAN_FREQ` of its spectral window
/// (in the MS's order), its `CORR_TYPE`, the field's `PHASE_DIR` (radians)
/// and the rows of the MS.
#[derive(Clone, Debug)]
pub struct Band {
    pub freq: Vec<f64>,
    pub correlations: Vec<i32>,
    pub phase_dir: (f64, f64),
    pub rows_total: u64,
}

pub fn band(path: &Path, sel: &Selection) -> Result<Band, String> {
    let opened = Opened::open(path)?;
    let main = opened.main();
    let (freq, correlations, phase_dir) = spectral(path, &main, sel)?;
    Ok(Band {
        freq,
        correlations,
        phase_dir,
        rows_total: main.nrows(),
    })
}

/// The rows of `path` the selection takes, in row order.
pub fn selected_rows(path: &Path, sel: &Selection) -> Result<Vec<u64>, String> {
    let opened = Opened::open(path)?;
    selected(&opened.main(), sel)
}

pub(super) fn selected_locked(table: &Table, sel: &Selection) -> Result<Vec<u64>, String> {
    selected(&Main::Table(table), sel)
}

fn selected(main: &Main, sel: &Selection) -> Result<Vec<u64>, String> {
    let nrows = main.nrows();
    let mut rows = Vec::new();
    let mut start = 0;
    while start < nrows {
        let count = sel.chunk_rows.max(1).min(nrows - start);
        let keep = mask_rows(main, sel, start, count)?;
        rows.extend((0..count).filter(|&i| keep[i as usize]).map(|i| start + i));
        start += count;
    }
    Ok(rows)
}

/// The UVW of `rows` (ascending), `per_block` rows at a time in their order,
/// given to `f`; see [`uvw_of`].
pub fn selected_uvw(
    path: &Path,
    rows: &[u64],
    per_block: usize,
    chunk: u64,
    mut f: impl FnMut(&[f64]) -> Result<(), String>,
) -> Result<(), String> {
    let opened = Opened::open(path)?;
    visit_uvw(&opened.main(), rows, per_block, chunk, &mut f)
}

pub(super) fn check_locked_uvw(
    table: &Table,
    rows: &[u64],
    per_block: usize,
    chunk: u64,
    f: impl FnMut(&[f64]) -> Result<(), String>,
) -> Result<(), String> {
    visit_uvw(&Main::Table(table), rows, per_block, chunk, f)
}

fn visit_uvw(
    main: &Main,
    rows: &[u64],
    per_block: usize,
    chunk: u64,
    mut f: impl FnMut(&[f64]) -> Result<(), String>,
) -> Result<(), String> {
    for block in rows.chunks(per_block.max(1)) {
        f(&uvw_of(block, chunk, |rows| main.read_rows("UVW", rows))?)?;
    }
    Ok(())
}

/// The UVW of `rows` (ascending) from `read`, which is asked for at most
/// `chunk` rows at a time and never for a row that is not in `rows`.
pub(crate) fn uvw_of(
    rows: &[u64],
    chunk: u64,
    mut read: impl FnMut(&[u64]) -> Result<ColumnData, String>,
) -> Result<Vec<f64>, String> {
    let mut out = Vec::with_capacity(3 * rows.len());
    for part in rows.chunks(chunk.max(1) as usize) {
        let uvw = doubles(&read(part)?, "UVW")?;
        if uvw.len() != 3 * part.len() {
            return Err("UVW is not three doubles per row".into());
        }
        out.extend_from_slice(&uvw);
    }
    Ok(out)
}

/// Indices of the two parallel hands (or one Stokes I correlation), public
/// for the model writer.
pub fn parallel_hand_indices(corr: &[i32]) -> Result<(usize, usize), String> {
    parallel_hands(corr)
}

/// Read the selected rows of a Measurement Set as Stokes I.
pub fn read_ms(path: &Path, sel: &Selection) -> Result<StokesI, String> {
    read_ms_sink(path, sel, None, None)
}

/// [`read_ms`] chunk by chunk (`-reorder`, research/gemclean-memory2.md):
/// `sink` receives each chunk's selected rows, formed by the same code as
/// [`read_ms`]'s (so with the same values), in row order; the result holds
/// the header fields only (no rows).
pub fn read_ms_chunks(path: &Path, sel: &Selection, sink: ChunkSink) -> Result<StokesI, String> {
    read_ms_sink(path, sel, Some(sink), None)
}

/// A receiver of [`read_ms_chunks`]'s chunks.
pub type ChunkSink<'a> = &'a mut dyn FnMut(&StokesI) -> Result<(), String>;

/// [`read_ms_chunks`] for several polarisations in one pass (issue #465):
/// each range of rows is read and decoded once and every polarisation of
/// `pols` formed from it, by the same code as a read of that polarisation
/// alone. `sink` receives one [`StokesI`] per polarisation, in `pols`' order,
/// for each range in row order; each holds the range's uvw and row flags.
/// `sel.polarization` is not used.
pub fn read_ms_chunks_pols(
    path: &Path,
    sel: &Selection,
    pols: &[Pol],
    sink: PolsSink,
) -> Result<StokesI, String> {
    read_pols_sink(path, sel, pols, sink, None)
}

/// A receiver of [`read_ms_chunks_pols`]'s ranges.
pub type PolsSink<'a> = &'a mut dyn FnMut(&[StokesI]) -> Result<(), String>;

/// `workers`: the chunks formed at once, in place of [`read_workers`]'s
/// (tests).
fn read_ms_sink(
    path: &Path,
    sel: &Selection,
    sink: Option<ChunkSink>,
    workers: Option<usize>,
) -> Result<StokesI, String> {
    if let Some(f) = sink {
        // `-reorder`: the sink path of several polarisations, with one.
        let mut one = |c: &[StokesI]| f(&c[0]);
        return read_pols_sink(path, sel, &[sel.polarization], &mut one, workers);
    }
    read_in_memory(path, sel, workers.map(|w| (w, u64::MAX)))
}

/// [`read_ms`]: `force`, the ranges formed at once and their rows, in place
/// of [`read_workers`]' and [`read_ranges`]' (tests).
fn read_in_memory(
    path: &Path,
    sel: &Selection,
    force: Option<(usize, u64)>,
) -> Result<StokesI, String> {
    let opened = Opened::open(path)?;
    let main = opened.main();
    let nrows = main.nrows();
    let (freq, correlations, dir) = spectral(path, &main, sel)?;
    let (_, a, b, direct) = pol_form(sel.polarization, &correlations)?;
    let nchan = freq.len();
    let ncorr = correlations.len();
    let weight_spectrum = weight_spectrum_of(path, &main, nchan, ncorr)?;
    let mut out = StokesI {
        uvw: Vec::new(),
        freq,
        vis: Vec::new(),
        weight: Vec::new(),
        flag_row: Vec::new(),
        phase_dir: dir,
        rows_total: nrows,
        correlations,
        weight_spectrum,
        nonfinite: NonFinite::default(),
    };
    let selected = |start: u64, count: u64| mask_rows(&main, sel, start, count);
    let step = chunk_step(sel, nchan, ncorr);
    let chunks: Vec<(u64, u64)> = (0..nrows)
        .step_by(step as usize)
        .map(|s| (s, step.min(nrows - s)))
        .collect();
    let form = Former {
        main: &main,
        sel,
        nchan,
        ncorr,
        a,
        b,
        direct,
        weight_spectrum,
        nonfinite: Counts::default(),
    };
    let table = matches!(main, Main::Table(_));
    // Several chunks at once (issue #440): the read and decode of a chunk
    // ran on one thread at 164 MB/s while the pool idled. A source read
    // through the extension takes the GIL per call, so it stays on this
    // thread; so does a single chunk.
    // The row masks of every chunk (four integer columns, small), kept for
    // the second pass. Counting the selected rows first allocates each array
    // once at its size: grown by doubling, the visibilities would pass
    // through up to three times their size.
    let masks: Vec<Vec<bool>> = if table && chunks.len() > 1 {
        chunks
            .par_iter()
            .map(|&(s, c)| selected(s, c))
            .collect::<Result<_, _>>()?
    } else {
        chunks
            .iter()
            .map(|&(s, c)| selected(s, c))
            .collect::<Result<_, _>>()?
    };
    let kept: Vec<usize> = masks
        .iter()
        .map(|m| m.iter().filter(|&&k| k).count())
        .collect();
    let rows: usize = kept.iter().sum();
    let (workers, range) = if !table {
        (1, step)
    } else if let Some((w, r)) = force {
        (w.max(1), r.clamp(1, step))
    } else {
        let (chunk_bytes, output_bytes) = (step as usize * nchan * ncorr * 8, rows * nchan * 12);
        let threads = rayon::current_num_threads();
        let w = read_workers(chunk_bytes, output_bytes, threads);
        (w, read_ranges(step, w, chunk_bytes, output_bytes, threads))
    };
    // When the floor, not the output, sets the workers, each chunk is read
    // and formed as ranges of `range` rows (issue #489), so the rows in
    // flight stay at the output rule's chunks while the floor's workers
    // read; the masks were counted per chunk and are split with them.
    let (chunks, masks, kept) = if range < step {
        let mut split = (Vec::new(), Vec::new(), Vec::new());
        for (&(s, c), m) in chunks.iter().zip(&masks) {
            for off in (0..c).step_by(range as usize) {
                let n = range.min(c - off);
                let part = m[off as usize..(off + n) as usize].to_vec();
                split.2.push(part.iter().filter(|&&k| k).count());
                split.0.push((s + off, n));
                split.1.push(part);
            }
        }
        split
    } else {
        (chunks, masks, kept)
    };
    let workers = workers.min(chunks.len().max(1));
    // Every chunk's place in the output is fixed by the counts, so the
    // order, and every value, is that of the serial loop whatever the
    // schedule.
    out.uvw = vec![0.0; 3 * rows];
    out.flag_row = vec![false; rows];
    let cells = rows * nchan;
    if workers > 1 {
        (0..cells)
            .into_par_iter()
            .map(|_| Complex::new(0.0, 0.0))
            .collect_into_vec(&mut out.vis);
        (0..cells)
            .into_par_iter()
            .map(|_| 0.0f32)
            .collect_into_vec(&mut out.weight);
    } else {
        out.vis = vec![Complex::new(0.0, 0.0); cells];
        out.weight = vec![0.0; cells];
    }
    let mut slots = Vec::with_capacity(chunks.len());
    {
        let (mut uvw, mut flag_row) = (&mut out.uvw[..], &mut out.flag_row[..]);
        let (mut vis, mut weight) = (&mut out.vis[..], &mut out.weight[..]);
        for &k in &kept {
            let (u, ur) = std::mem::take(&mut uvw).split_at_mut(3 * k);
            let (f, fr) = std::mem::take(&mut flag_row).split_at_mut(k);
            let (v, vr) = std::mem::take(&mut vis).split_at_mut(k * nchan);
            let (w, wr) = std::mem::take(&mut weight).split_at_mut(k * nchan);
            (uvw, flag_row, vis, weight) = (ur, fr, vr, wr);
            slots.push(Mutex::new(Some(ChunkOut {
                uvw: u,
                flag_row: f,
                vis: v,
                weight: w,
            })));
        }
    }
    let one = |i: usize| -> Result<(), String> {
        if kept[i] == 0 {
            return Ok(());
        }
        let slot = slots[i]
            .lock()
            .unwrap_or_else(|e| e.into_inner())
            .take()
            .expect("each chunk is formed once");
        let (start, count) = chunks[i];
        form.chunk(start, count, &masks[i], slot)
    };
    if workers == 1 {
        (0..chunks.len()).try_for_each(one)?;
    } else {
        // Each worker takes the next chunk (or range) in row order, so at
        // most `workers` of them are in memory and the reads stay
        // near-sequential.
        // The first error in row order is returned.
        let next = std::sync::atomic::AtomicUsize::new(0);
        let failed: Mutex<Option<(usize, String)>> = Mutex::new(None);
        rayon::scope(|s| {
            for _ in 0..workers {
                s.spawn(|_| {
                    loop {
                        let i = next.fetch_add(1, std::sync::atomic::Ordering::Relaxed);
                        if i >= chunks.len() {
                            break;
                        }
                        if failed
                            .lock()
                            .unwrap_or_else(|e| e.into_inner())
                            .as_ref()
                            .is_some_and(|(j, _)| *j < i)
                        {
                            break;
                        }
                        if let Err(e) = one(i) {
                            let mut f = failed.lock().unwrap_or_else(|e| e.into_inner());
                            if f.as_ref().is_none_or(|(j, _)| i < *j) {
                                *f = Some((i, e));
                            }
                        }
                    }
                });
            }
        });
        if let Some((_, e)) = failed.into_inner().unwrap_or_else(|e| e.into_inner()) {
            return Err(e);
        }
    }
    drop(slots);
    out.nonfinite = form.nonfinite.get();
    Ok(out)
}

/// A polarisation and the correlations it is formed from: (polarisation,
/// a, b, direct), as [`Former`] takes them.
type PolForm = (Pol, usize, usize, bool);

/// Stokes I by [`stokes_cell`]'s rule from the parallel hands, any other
/// polarisation by [`stokes::correlation_indices`].
fn pol_form(pol: Pol, correlations: &[i32]) -> Result<PolForm, String> {
    match pol {
        Pol::I => {
            let (a, b) = parallel_hands(correlations)?;
            Ok((pol, a, b, false))
        }
        p => {
            let (a, b, direct) = stokes::correlation_indices(p, correlations)?;
            Ok((p, a, b, direct))
        }
    }
}

/// WSClean's rule (`OpenWeightSpectrumColumn`: `isDefined(0)`): the
/// column is used when row 0 holds a cell of the data's shape; a declared
/// column whose cells were never written falls back to WEIGHT (task W6).
/// Warn on a readable mismatch and propagate failures to read the cell.
fn weight_spectrum_of(
    path: &Path,
    main: &Main,
    nchan: usize,
    ncorr: usize,
) -> Result<bool, String> {
    const NAME: &str = "WEIGHT_SPECTRUM";
    if main.nrows() == 0 || !main.has(NAME) {
        main.check_fallback(NAME)?;
        return Ok(false);
    }
    let cell = match main {
        Main::Table(t) => first_cell(t, NAME)?,
        Main::Source(s, _) => s
            .first_cell(NAME)
            .map_err(|e| format!("{}: {NAME}: {e}", path.display()))?,
    };
    let Some(data) = cell else {
        main.check_fallback(NAME)?;
        return Ok(false);
    };
    // External row sources supply bytes without cell axes.
    if data.dtype != Some(DataType::Float)
        || data.bytes.len() != nchan * ncorr * 4
        || (!data.shape.is_empty() && data.shape != [ncorr as i64, nchan as i64])
    {
        main.check_fallback(NAME)?;
        eprintln!(
            "gemclean: warning: {}: {NAME} row 0: expected float32 shape [{ncorr}, {nchan}], found {:?} shape {:?} ({} bytes), using WEIGHT",
            path.display(),
            data.dtype,
            data.shape,
            data.bytes.len()
        );
        return Ok(false);
    }
    Ok(true)
}

/// The rows of a chunk: at most `chunk_rows`, and at most about 256 MB of
/// complex cells per chunk: a chunk holds its cells several times over (the
/// column's bytes, the decoded values, flags and weights), so 20,000 rows of
/// 4,096 channels and four correlations held 7 GB at once
/// (research/gemclean-memory.md). Rows are independent, so the values do not
/// depend on it.
fn chunk_step(sel: &Selection, nchan: usize, ncorr: usize) -> u64 {
    sel.chunk_rows
        .max(1)
        .min(((1u64 << 28) / (nchan * ncorr).max(1) as u64 / 8).max(64))
}

/// `-reorder`'s read ([`read_ms_chunks`], [`read_ms_chunks_pols`]):
/// `workers` in place of [`reorder_workers`]'s (tests).
fn read_pols_sink(
    path: &Path,
    sel: &Selection,
    pols: &[Pol],
    sink: PolsSink,
    workers: Option<usize>,
) -> Result<StokesI, String> {
    let opened = Opened::open(path)?;
    let main = opened.main();
    let nrows = main.nrows();
    let (freq, correlations, dir) = spectral(path, &main, sel)?;
    let forms: Vec<PolForm> = pols
        .iter()
        .map(|&p| pol_form(p, &correlations))
        .collect::<Result<_, _>>()?;
    let first = *forms.first().ok_or("no polarisation to read")?;
    let npol = forms.len();
    let nchan = freq.len();
    let ncorr = correlations.len();
    let weight_spectrum = weight_spectrum_of(path, &main, nchan, ncorr)?;
    let mut head = StokesI {
        uvw: Vec::new(),
        freq,
        vis: Vec::new(),
        weight: Vec::new(),
        flag_row: Vec::new(),
        phase_dir: dir,
        rows_total: nrows,
        correlations,
        weight_spectrum,
        nonfinite: NonFinite::default(),
    };
    let step = chunk_step(sel, nchan, ncorr);
    let form = Former {
        main: &main,
        sel,
        nchan,
        ncorr,
        a: first.1,
        b: first.2,
        direct: first.3,
        weight_spectrum,
        nonfinite: Counts::default(),
    };
    let table = matches!(main, Main::Table(_));
    // On several threads (issue #447): each chunk's rows are read and formed
    // as 2 W ranges, W at a time on the pool, and handed to the sink in row
    // order on this thread while the next W form. The rows alive at once
    // (one wave sunk, one forming) are at most a chunk's. A source read
    // through the extension (the GIL) and W = 1 read chunk by chunk on this
    // thread. A Measurement Set shorter than a chunk is split as one chunk.
    let span = step.min(nrows).max(1);
    let workers = if !table {
        1
    } else if let Some(w) = workers {
        w.max(1)
    } else {
        reorder_workers(span, rayon::current_num_threads())
    };
    // A range holds every polarisation's formed cells (12 bytes each per
    // polarisation) on top of its decoded columns, so with several
    // polarisations its rows are divided by their number (at least
    // REORDER_RANGE_ROWS): the bytes alive at once stay at about one
    // polarisation's (issue #465; formed at full length, four
    // polarisations raised the memory test's peak heap from 122 to 219 MB
    // against its 227 MB bound on nash).
    let range = if workers > 1 {
        let one = span.div_ceil(2 * workers as u64).max(1);
        if npol > 1 {
            one.div_ceil(npol as u64).max(REORDER_RANGE_ROWS.min(one))
        } else {
            one
        }
    } else {
        step
    };
    let ranges: Vec<(u64, u64)> = (0..nrows)
        .step_by(range as usize)
        .map(|s| (s, range.min(nrows - s)))
        .collect();
    // Each range's columns are read and decoded once, and every
    // polarisation formed from them (issue #465).
    let form_range = |(start, count): (u64, u64)| -> Result<Option<Formed>, String> {
        let keep = mask_rows(&main, sel, start, count)?;
        let kept = keep.iter().filter(|&&k| k).count();
        if kept == 0 {
            return Ok(None);
        }
        let mut r = Formed {
            uvw: vec![0.0; 3 * kept],
            flag_row: vec![false; kept],
            vis: (0..npol)
                .map(|_| vec![Complex::new(0.0, 0.0); kept * nchan])
                .collect(),
            weight: (0..npol).map(|_| vec![0.0; kept * nchan]).collect(),
        };
        let mut cells: Vec<(&mut [Complex<f32>], &mut [f32])> = r
            .vis
            .iter_mut()
            .zip(r.weight.iter_mut())
            .map(|(v, w)| (&mut v[..], &mut w[..]))
            .collect();
        form.chunk_pols(
            start,
            count,
            &keep,
            &forms,
            &mut r.uvw,
            &mut r.flag_row,
            &mut cells,
        )?;
        drop(cells);
        Ok(Some(r))
    };
    // One range to the sink: a Stokes set per polarisation, each with the
    // range's uvw and row flags.
    let mut outs: Vec<StokesI> = (0..npol).map(|_| head.clone()).collect();
    let mut hand = |r: Formed| -> Result<(), String> {
        let Formed {
            mut uvw,
            mut flag_row,
            vis,
            weight,
        } = r;
        for (p, (v, w)) in vis.into_iter().zip(weight).enumerate() {
            let o = &mut outs[p];
            (o.uvw, o.flag_row) = if p + 1 == npol {
                (std::mem::take(&mut uvw), std::mem::take(&mut flag_row))
            } else {
                (uvw.clone(), flag_row.clone())
            };
            (o.vis, o.weight) = (v, w);
        }
        let done = sink(&outs);
        for o in outs.iter_mut() {
            o.uvw = Vec::new();
            o.flag_row = Vec::new();
            o.vis = Vec::new();
            o.weight = Vec::new();
        }
        done
    };
    if workers == 1 {
        // Chunk by chunk in row order, each handed to the sink.
        for &r in &ranges {
            if let Some(r) = form_range(r)? {
                hand(r)?;
            }
        }
        head.nonfinite = form.nonfinite.get();
        return Ok(head);
    }
    let form_wave = |wave: &[(u64, u64)]| -> Vec<Result<Option<Formed>, String>> {
        wave.par_iter().map(|&r| form_range(r)).collect()
    };
    let waves: Vec<&[(u64, u64)]> = ranges.chunks(workers).collect();
    let mut ready = waves.first().map(|w| form_wave(w)).unwrap_or_default();
    for k in 0..waves.len() {
        let mut next = Vec::new();
        let mut sunk = Ok(());
        rayon::in_place_scope(|s| {
            if let Some(w) = waves.get(k + 1) {
                let next = &mut next;
                let form_wave = &form_wave;
                s.spawn(move |_| *next = form_wave(w));
            }
            // In row order; the first error ends the read, after the rows
            // before it were sunk.
            sunk = std::mem::take(&mut ready).into_iter().try_for_each(|r| {
                let Some(r) = r? else { return Ok(()) };
                hand(r)
            });
        });
        sunk?;
        ready = next;
    }
    head.nonfinite = form.nonfinite.get();
    Ok(head)
}

/// The chunks [`read_ms`] reads and forms at once (issues #440, #453), from
/// the bytes of one chunk's complex cells (eight per correlation, as the
/// column reads), the bytes of the output (twelve per selected visibility:
/// Stokes value and weight) and the pool's threads. A chunk holds about
/// [`READ_CHUNK_FACTOR`] times its cells while it is formed (the column's
/// bytes, the decoded values, flags and weights). The chunks in flight hold
/// at most [`READ_BUDGET_BYTES`] of cells, and at most the output's size in
/// all, so the read's peak stays under twice the output, which the weights
/// pass that follows reaches anyway. A small output would get one chunk at a
/// time from that rule (dev-smoke's 0.46 GB of Stokes I: one 164 MB chunk),
/// so the output's bound never lowers the count below
/// [`READ_FLOOR_WORKERS`] chunks holding at most [`READ_FLOOR_BYTES`] of
/// cells; at least one chunk, at most the pool's threads. Since issue #489
/// the floor's workers read ranges of the chunks the output's rule allows
/// ([`read_ranges`]), not a chunk each, so the floor costs read calls, not
/// memory.
fn read_workers(chunk_bytes: usize, output_bytes: usize, threads: usize) -> usize {
    let chunk_bytes = chunk_bytes.max(1);
    let by_budget = READ_BUDGET_BYTES / chunk_bytes;
    let by_output = output_bytes / (READ_CHUNK_FACTOR * chunk_bytes);
    let floor = READ_FLOOR_WORKERS.min(READ_FLOOR_BYTES / chunk_bytes);
    by_output.max(floor).min(by_budget).clamp(1, threads.max(1))
}

/// The rows of [`read_ms`]'s ranges (issue #489): a chunk's `step` rows
/// when the output rule sets the `workers` (one chunk each), else the rows
/// of the chunks that rule allows in flight divided among the floor's
/// workers, at least [`REORDER_RANGE_ROWS`] (shorter ranges would decode the
/// storage tiles at their edges twice). Rows are independent and every
/// range's place in the output is fixed by the counts, so the values do not
/// depend on it. On the memory test's case (`-j 2`) the floor read both
/// chunks at once, 47-57 MB over one at a time; on dev-smoke four 164 MB
/// chunks.
fn read_ranges(
    step: u64,
    workers: usize,
    chunk_bytes: usize,
    output_bytes: usize,
    threads: usize,
) -> u64 {
    let chunk_bytes = chunk_bytes.max(1);
    let in_flight = (output_bytes / (READ_CHUNK_FACTOR * chunk_bytes))
        .min(READ_BUDGET_BYTES / chunk_bytes)
        .clamp(1, threads.max(1));
    if workers <= in_flight {
        return step;
    }
    (step * in_flight as u64)
        .div_ceil(workers as u64)
        .max(REORDER_RANGE_ROWS.min(step))
}

/// The bytes of complex cells of all the chunks in flight: at D's 4,096
/// channels a chunk is 256 MB of cells, so at most eight, about 5 GB in all
/// while formed, against D's 43 GB of Stokes I values and weights.
const READ_BUDGET_BYTES: usize = 2 << 30;

/// A chunk's bytes while it is formed, over its complex cells' bytes
/// (the column's bytes and the decoded values, 2, flags and weights, about
/// 0.6; rounded up). Since issue #464 the decoded values are the column's
/// bytes ([`F32Cells`]), so a chunk holds about 1.6; the factor stays 3 so
/// that the workers, and the read's speed, are unchanged by that fix.
const READ_CHUNK_FACTOR: usize = 3;

/// The chunks read at once however small the output (issue #453): with one,
/// dev-smoke's image read took 6.5 s; with eight (no output bound) 1.3 s,
/// for 0.6-0.9 GB more peak RSS. Four takes most of that gain for about
/// half the memory.
const READ_FLOOR_WORKERS: usize = 4;

/// The cells of the floor's chunks: 1 GiB, so the floor adds at most about
/// 3 GiB while formed at [`READ_CHUNK_FACTOR`] (on dev-smoke, eight 164 MB
/// chunks raised the peak by 0.6-0.9 GB, about 0.1 GB per chunk), and at
/// D's 256 MB chunks still four.
const READ_FLOOR_BYTES: usize = 1 << 30;

/// The ranges `-reorder`'s read forms at once (issue #447), from a chunk's
/// rows (`step`) and the pool's threads: each range holds a chunk's rows over
/// twice the workers, and at least [`REORDER_RANGE_ROWS`] (ranges shorter
/// than a few storage tiles would decode the tiles at their edges twice);
/// at least one, at most the pool's threads.
fn reorder_workers(step: u64, threads: usize) -> usize {
    let by_rows = (step / (2 * REORDER_RANGE_ROWS)) as usize;
    by_rows.clamp(1, threads.max(1))
}

/// The fewest rows in a range of `-reorder`'s parallel read.
const REORDER_RANGE_ROWS: u64 = 256;

/// A range's selected rows formed by `-reorder`'s read, waiting for the
/// sink: uvw and row flags, and per polarisation the visibilities and
/// weights.
struct Formed {
    uvw: Vec<f64>,
    flag_row: Vec<bool>,
    vis: Vec<Vec<Complex<f32>>>,
    weight: Vec<Vec<f32>>,
}

/// A chunk's place in the output: its selected rows' `uvw` (3 per row),
/// row flags, visibilities and weights (`nchan` per row).
struct ChunkOut<'a> {
    uvw: &'a mut [f64],
    flag_row: &'a mut [bool],
    vis: &'a mut [Complex<f32>],
    weight: &'a mut [f32],
}

/// What forming a chunk's Stokes values needs: the input, the selection and
/// the band's layout.
struct Former<'a> {
    main: &'a Main<'a>,
    sel: &'a Selection,
    nchan: usize,
    ncorr: usize,
    a: usize,
    b: usize,
    direct: bool,
    weight_spectrum: bool,
    /// What the chunks met (issue #381), summed over the workers.
    nonfinite: Counts,
}

/// [`NonFinite`] summed by the chunks formed in parallel.
#[derive(Default)]
struct Counts {
    uvw_rows: AtomicU64,
    data_cells: AtomicU64,
    weight_cells: AtomicU64,
}

impl Counts {
    fn get(&self) -> NonFinite {
        NonFinite {
            uvw_rows: self.uvw_rows.load(Ordering::Relaxed),
            data_cells: self.data_cells.load(Ordering::Relaxed),
            weight_cells: self.weight_cells.load(Ordering::Relaxed),
        }
    }
}

/// Whether every value is finite: an exponent of all ones is NaN or
/// infinite. Branch-free over the slice, so it vectorises; it runs on every
/// row read (issue #381).
fn all_finite(xs: &[f32]) -> bool {
    !xs.iter().fold(false, |acc, x| {
        acc | (x.to_bits() & 0x7f80_0000 == 0x7f80_0000)
    })
}

/// The unflagged cells of a row (interleaved complex `d`, flags `f`) whose
/// value is not finite.
fn nonfinite_data_cells(d: &[f32], f: &[u8]) -> u64 {
    f.iter()
        .zip(d.as_chunks::<2>().0)
        .filter(|(f, c)| **f == 0 && !(c[0].is_finite() && c[1].is_finite()))
        .count() as u64
}

/// A row's weights and flags with every non-finite weight set to 0 and
/// its cell flagged, and the number of those cells that were unflagged.
fn flag_nonfinite_weights(w: &[f32], f: &[u8]) -> (Vec<f32>, Vec<u8>, u64) {
    let (mut w, mut f) = (w.to_vec(), f.to_vec());
    let mut n = 0;
    for (w, f) in w.iter_mut().zip(f.iter_mut()) {
        if !w.is_finite() {
            n += u64::from(*f == 0);
            *w = 0.0;
            *f = 1;
        }
    }
    (w, f, n)
}

impl Former<'_> {
    /// Read rows `start..start + count`, apply the gains, and write the rows
    /// `keep` selects, in row order, into `out`.
    fn chunk(&self, start: u64, count: u64, keep: &[bool], out: ChunkOut) -> Result<(), String> {
        let form = (self.sel.polarization, self.a, self.b, self.direct);
        self.chunk_pols(
            start,
            count,
            keep,
            &[form],
            out.uvw,
            out.flag_row,
            &mut [(out.vis, out.weight)],
        )
    }

    /// [`Former::chunk`] for several polarisations (issue #465): the rows
    /// are read, and the gains applied, once; each polarisation of `forms`
    /// is then formed into its `cells` (visibilities, weights) by the same
    /// code as a read of it alone.
    #[allow(clippy::too_many_arguments)]
    fn chunk_pols(
        &self,
        start: u64,
        count: u64,
        keep: &[bool],
        forms: &[PolForm],
        out_uvw: &mut [f64],
        out_flag_row: &mut [bool],
        cells_out: &mut [(&mut [Complex<f32>], &mut [f32])],
    ) -> Result<(), String> {
        let (main, sel, nchan, ncorr) = (self.main, self.sel, self.nchan, self.ncorr);
        let flag_row = bools(main.read("FLAG_ROW", start, count)?, "FLAG_ROW")?;
        let uvw = doubles(&main.read("UVW", start, count)?, "UVW")?;
        let mut data = complex_f32(main.read(&sel.data_column, start, count)?, &sel.data_column)?;
        if let Some(p) = perturbation() {
            p.apply(&mut data, start, nchan * ncorr);
        }
        if let Some(g) = &sel.gains {
            if data.len() != count as usize * nchan * ncorr * 2 {
                return err(format!(
                    "rows {start}..{}: {} does not hold {ncorr} correlations × {nchan} channels",
                    start + count,
                    sel.data_column
                ));
            }
            apply_row_gains(g, main, start, keep, nchan, ncorr, &mut data)?;
        }
        let flag = bools(main.read("FLAG", start, count)?, "FLAG")?;
        let weights = if sel.unit_weights {
            F32Cells::Owned(vec![1.0f32; count as usize * nchan * ncorr])
        } else if self.weight_spectrum {
            float_cells(
                main.read("WEIGHT_SPECTRUM", start, count)?,
                "WEIGHT_SPECTRUM",
            )?
        } else {
            let w = floats(&main.read("WEIGHT", start, count)?, "WEIGHT")?;
            let mut full = Vec::with_capacity(count as usize * nchan * ncorr);
            for row in w.chunks_exact(ncorr) {
                for _ in 0..nchan {
                    full.extend_from_slice(row);
                }
            }
            F32Cells::Owned(full)
        };
        let cells = nchan * ncorr;
        if data.len() != count as usize * cells * 2
            || flag.len() != count as usize * cells
            || weights.len() != count as usize * cells
        {
            return err(format!(
                "rows {start}..{}: data, FLAG or weights do not hold {ncorr} correlations × {nchan} channels",
                start + count
            ));
        }
        let kept: Vec<usize> = (0..keep.len()).filter(|&i| keep[i]).collect();
        // Issue #381: a row whose UVW is not finite is flagged, its uvw set
        // to 0 and its weights to 0, so no NaN reaches the gridders' w range
        // or a uv cell.
        let mut bad_uvw = vec![false; kept.len()];
        let mut uvw_rows = 0u64;
        for (j, &i) in kept.iter().enumerate() {
            let u = &uvw[3 * i..3 * i + 3];
            if u.iter().all(|x| x.is_finite()) {
                out_uvw[3 * j..3 * j + 3].copy_from_slice(u);
                out_flag_row[j] = flag_row[i] != 0;
            } else {
                out_uvw[3 * j..3 * j + 3].fill(0.0);
                out_flag_row[j] = true;
                bad_uvw[j] = true;
                uvw_rows += 1;
            }
        }
        let mut counts = (0u64, 0u64);
        for (p, (&(pol, a, b, direct), (out_vis, out_weight))) in
            forms.iter().zip(cells_out.iter_mut()).enumerate()
        {
            // Stokes values per row in parallel: the rows are independent.
            let found = out_vis
                .par_chunks_mut(nchan)
                .zip(out_weight.par_chunks_mut(nchan))
                .zip(kept.par_iter().zip(bad_uvw.par_iter()))
                .map(|((vis, wgt), (&i, &bad))| {
                    if bad {
                        vis.fill(Complex::new(0.0, 0.0));
                        wgt.fill(0.0);
                        return (0, 0);
                    }
                    let row = i * cells..(i + 1) * cells;
                    let (drow, wrow, frow) = (
                        &data[2 * row.start..2 * row.end],
                        &weights[row.clone()],
                        &flag[row],
                    );
                    // Counted once, on the first polarisation formed.
                    let data_cells = if p == 0 && !all_finite(drow) {
                        nonfinite_data_cells(drow, frow)
                    } else {
                        0
                    };
                    // A non-finite weight is flagged in a copy of the row's
                    // weights and flags; finite rows are formed as before.
                    let held;
                    let (wrow, frow, weight_cells) = if all_finite(wrow) {
                        (wrow, frow, 0)
                    } else {
                        let (w, f, n) = flag_nonfinite_weights(wrow, frow);
                        held = (w, f);
                        (&held.0[..], &held.1[..], if p == 0 { n } else { 0 })
                    };
                    for ch in 0..nchan {
                        let cell = ch * ncorr;
                        let (d, w, f) = (
                            &drow[2 * cell..2 * (cell + ncorr)],
                            &wrow[cell..cell + ncorr],
                            &frow[cell..cell + ncorr],
                        );
                        let (v, w) = if pol == Pol::I {
                            stokes_cell(d, w, f, a, b)
                        } else {
                            stokes::cell(pol, d, w, f, a, b, direct)
                        };
                        vis[ch] = Complex::new(v.0, v.1);
                        wgt[ch] = w;
                    }
                    (data_cells, weight_cells)
                })
                .reduce(|| (0, 0), |x, y| (x.0 + y.0, x.1 + y.1));
            counts = (counts.0 + found.0, counts.1 + found.1);
        }
        let n = &self.nonfinite;
        n.uvw_rows.fetch_add(uvw_rows, Ordering::Relaxed);
        n.data_cells.fetch_add(counts.0, Ordering::Relaxed);
        n.weight_cells.fetch_add(counts.1, Ordering::Relaxed);
        Ok(())
    }
}

/// `CHAN_WIDTH` of the spectral window of `sel`'s data description, in the
/// order of `CHAN_FREQ` (WSClean's channel widths, for the band edges of an
/// output channel).
pub fn channel_widths(path: &Path, sel: &Selection) -> Result<Vec<f64>, String> {
    if let Some(s) = source_for(path) {
        return Ok(s.band(sel.data_desc)?.1.iter().map(|w| w.abs()).collect());
    }
    let spw = match Table::open(path.join("DATA_DESCRIPTION")) {
        Ok(dd) if dd.nrows > sel.data_desc as u64 => ints(
            &read(&dd, "SPECTRAL_WINDOW_ID", sel.data_desc as u64, 1)?,
            "SPECTRAL_WINDOW_ID",
        )?[0],
        _ => sel.data_desc,
    };
    let spw_table = Table::open(path.join("SPECTRAL_WINDOW")).map_err(|e| e.to_string())?;
    let width = doubles(
        &read(&spw_table, "CHAN_WIDTH", spw as u64, 1)?,
        "CHAN_WIDTH",
    )?;
    Ok(width.iter().map(|w| w.abs()).collect())
}

/// Gridding weights and WSClean's header counters.
#[derive(Clone, Debug)]
pub struct GriddingWeights {
    /// `rows × nchan`, Stokes I weight × imaging weight.
    pub weights: Vec<f64>,
    /// `WSCNVIS`: visibilities with a nonzero weight.
    pub count: u64,
    /// `WSCIMGWG`: the sum of the gridding weights.
    pub total: f64,
    /// `WSCVWSUM`: Stokes I weights where the gridding weight is nonzero.
    pub visibility_weight_sum: f64,
    pub padded: usize,
}

/// WSClean's `-weight` on an image of `size` pixels of `scale` radians.
pub fn gridding_weights(
    data: &StokesI,
    class: WeightClass,
    size: usize,
    scale: f64,
) -> Result<GriddingWeights, String> {
    gridding_weights_tapered(
        data,
        class,
        size,
        scale,
        &UvTapers::default(),
        DEFAULT_PADDING,
        GridOptions::default(),
    )
}

/// WSClean's default `-padding`: the weight grid is the image size times
/// this, rounded up to a multiple of four ([`padded_size`]).
pub const DEFAULT_PADDING: f64 = 1.2;

/// [`gridding_weights`] with WSClean's tapers and uv-range cuts (task G4),
/// its `-padding`, which sets the size of the weight grid and so the
/// uv cell of uniform and Briggs weighting (research/flux-gap-65.md,
/// follow-up 2), and its super weight and rank filter (`grid`). The gridder
/// needs no image padding (ducc's wgridder is exact over the field), so the
/// padding acts on the weights only.
pub fn gridding_weights_tapered(
    data: &StokesI,
    class: WeightClass,
    size: usize,
    scale: f64,
    tapers: &UvTapers,
    padding: f64,
    grid: GridOptions,
) -> Result<GriddingWeights, String> {
    let (imaging, padded) = imaging_weights_of(data, class, size, scale, tapers, padding, grid)?;
    let nchan = data.freq.len();
    // Issue #496: the products are filled on the pool; the counters stay
    // one serial sum in row and channel order beside them, so they are the
    // serial loop's bit for bit.
    let mut weights = vec![0.0; imaging.len()];
    let ((), (count, total, vsum)) = rayon::join(
        || {
            if nchan == 0 {
                return;
            }
            weights
                .par_chunks_mut(nchan)
                .enumerate()
                .for_each(|(row, out)| {
                    if data.flag_row[row] {
                        return;
                    }
                    let k = row * nchan;
                    for ((g, &w), &i) in out
                        .iter_mut()
                        .zip(&data.weight[k..k + nchan])
                        .zip(&imaging[k..k + nchan])
                    {
                        *g = gridding_weight(w, i);
                    }
                });
        },
        || {
            let (mut count, mut total, mut vsum) = (0u64, 0.0, 0.0);
            for row in 0..data.rows() {
                if data.flag_row[row] {
                    continue;
                }
                let k = row * nchan;
                for (&w, &i) in data.weight[k..k + nchan].iter().zip(&imaging[k..k + nchan]) {
                    let g = gridding_weight(w, i);
                    if g != 0.0 {
                        count += 1;
                        total += g;
                        vsum += f64::from(w);
                    }
                }
            }
            (count, total, vsum)
        },
    );
    Ok(GriddingWeights {
        weights,
        count,
        total,
        visibility_weight_sum: vsum,
        padded,
    })
}

/// The gridding weight of a visibility of Stokes I weight `w` and imaging
/// weight `imaging`: their product in doubles.
#[inline]
pub fn gridding_weight(w: f32, imaging: f32) -> f64 {
    f64::from(w) * f64::from(imaging)
}

/// The imaging weights of [`gridding_weights_tapered`] (`rows × nchan`
/// floats, zero in FLAG_ROW rows) and the padded weight grid size, without
/// the products and counters.
pub fn imaging_weights_of(
    data: &StokesI,
    class: WeightClass,
    size: usize,
    scale: f64,
    tapers: &UvTapers,
    padding: f64,
    grid: GridOptions,
) -> Result<(Vec<f32>, usize), String> {
    let padded = padded_size(size, padding);
    let settings = WeightSettings {
        class,
        width: padded,
        height: padded,
        scale_x: scale,
        scale_y: scale,
        super_weight: grid.super_weight,
        rank_filter_level: grid.rank_filter_level,
        rank_filter_size: grid.rank_filter_size,
    };
    let wavelength: Vec<f64> = data.freq.iter().map(|f| SPEED_OF_LIGHT / f).collect();
    // FLAG_ROW rows stay out of the weight grid (research/ts-p1.md 14.1).
    let selected: Vec<bool> = data.flag_row.iter().map(|f| !f).collect();
    let (imaging, _) = imaging_weights_tapered(
        &settings,
        tapers,
        &data.uvw,
        &wavelength,
        &data.weight,
        &selected,
    )
    .map_err(|e| e.to_string())?;
    Ok((imaging, padded))
}

/// Arrays of a simulated observation for [`write_ms`]: one field, one
/// spectral window, four linear correlations.
pub struct MsArrays<'a> {
    /// `nrow × 3`, metres.
    pub uvw: &'a [f64],
    pub antenna1: &'a [i32],
    pub antenna2: &'a [i32],
    /// MJD seconds per row.
    pub time: &'a [f64],
    pub interval: f64,
    /// Hz.
    pub freq: &'a [f64],
    /// `nrow × nchan × 4` interleaved complex floats (corr fastest).
    pub data: &'a [f32],
    /// `nrow × nchan × 4` floats.
    pub weight_spectrum: &'a [f32],
    /// ITRF metres per antenna.
    pub antennas: &'a [[f64; 3]],
    pub dish_diameter: f64,
    /// (RA, Dec), radians.
    pub phase_dir: (f64, f64),
}

fn f32_bytes(v: &[f32]) -> Vec<u8> {
    v.iter().flat_map(|x| x.to_ne_bytes()).collect()
}

fn f64_bytes(v: &[f64]) -> Vec<u8> {
    v.iter().flat_map(|x| x.to_ne_bytes()).collect()
}

fn i32_bytes(v: &[i32]) -> Vec<u8> {
    v.iter().flat_map(|x| x.to_ne_bytes()).collect()
}

/// Write a new Measurement Set from arrays through the core's table writer
/// ([`crate::ms_create::default_ms`]): DATA, FLAG (all false) and
/// WEIGHT_SPECTRUM in tiled managers, the required scalars, and rows in
/// ANTENNA, DATA_DESCRIPTION, FIELD, POLARIZATION and SPECTRAL_WINDOW.
pub fn write_ms(path: &Path, a: &MsArrays) -> Result<(), String> {
    use crate::aipsio::{Record, tp};
    use crate::ms_create::{ManagerSpec, NewColumn, default_ms, new_coldesc};
    use crate::ms_write::TableWriter;
    let e = |e: crate::ms::MsError| e.to_string();
    let nrow = a.antenna1.len();
    let nchan = a.freq.len();
    let ncell = nrow * nchan * 4;
    if a.uvw.len() != 3 * nrow
        || a.antenna2.len() != nrow
        || a.time.len() != nrow
        || a.data.len() != 2 * ncell
        || a.weight_spectrum.len() != ncell
    {
        return Err("write_ms: array lengths disagree".into());
    }
    let cell = [4i64, nchan as i64];
    let tile = vec![4i64, nchan as i64, 1024];
    let tiled = |name: &str, dtype: i32| -> Result<_, String> {
        new_coldesc(&NewColumn {
            name: name.into(),
            dtype,
            array: true,
            ndim: 2,
            shape: cell.to_vec(),
            option: 4,
            max_length: 0,
            comment: String::new(),
            dm_type: "TiledShapeStMan".into(),
            dm_group: format!("Tiled{name}"),
            keywords: Record::default(),
        })
        .map_err(e)
    };
    let extra = [
        tiled("DATA", tp::COMPLEX)?,
        tiled("FLAG", tp::BOOL)?,
        tiled("WEIGHT_SPECTRUM", tp::FLOAT)?,
    ];
    let managers: Vec<ManagerSpec> = ["DATA", "FLAG", "WEIGHT_SPECTRUM"]
        .iter()
        .map(|name| ManagerSpec {
            kind: "TiledShapeStMan".into(),
            name: format!("Tiled{name}"),
            columns: vec![name.to_string()],
            tile: tile.clone(),
            ..Default::default()
        })
        .collect();
    let mut main = default_ms(path, &extra, &managers).map_err(e)?;
    main.add_rows(nrow as u64).map_err(e)?;
    let count = nrow as u64;
    main.put_column("UVW", 0, count, &[3], &f64_bytes(a.uvw))
        .map_err(e)?;
    main.put_column("ANTENNA1", 0, count, &[], &i32_bytes(a.antenna1))
        .map_err(e)?;
    main.put_column("ANTENNA2", 0, count, &[], &i32_bytes(a.antenna2))
        .map_err(e)?;
    main.put_column("TIME", 0, count, &[], &f64_bytes(a.time))
        .map_err(e)?;
    main.put_column("TIME_CENTROID", 0, count, &[], &f64_bytes(a.time))
        .map_err(e)?;
    let interval = vec![a.interval; nrow];
    main.put_column("INTERVAL", 0, count, &[], &f64_bytes(&interval))
        .map_err(e)?;
    main.put_column("EXPOSURE", 0, count, &[], &f64_bytes(&interval))
        .map_err(e)?;
    let zeros = vec![0i32; nrow];
    for name in [
        "ARRAY_ID",
        "DATA_DESC_ID",
        "FEED1",
        "FEED2",
        "FIELD_ID",
        "OBSERVATION_ID",
        "PROCESSOR_ID",
        "SCAN_NUMBER",
        "STATE_ID",
    ] {
        main.put_column(name, 0, count, &[], &i32_bytes(&zeros))
            .map_err(e)?;
    }
    main.put_column("FLAG_ROW", 0, count, &[], &vec![0u8; nrow])
        .map_err(e)?;
    let ones = vec![1.0f32; nrow * 4];
    main.put_column("WEIGHT", 0, count, &[4], &f32_bytes(&ones))
        .map_err(e)?;
    main.put_column("SIGMA", 0, count, &[4], &f32_bytes(&ones))
        .map_err(e)?;
    main.put_column("DATA", 0, count, &cell, &f32_bytes(a.data))
        .map_err(e)?;
    main.put_column("FLAG", 0, count, &cell, &vec![0u8; ncell])
        .map_err(e)?;
    main.put_column(
        "WEIGHT_SPECTRUM",
        0,
        count,
        &cell,
        &f32_bytes(a.weight_spectrum),
    )
    .map_err(e)?;
    main.close().map_err(e)?;

    let wait = std::time::Duration::from_millis(100);
    let open = |name: &str| TableWriter::open(path.join(name), 3, wait).map_err(e);

    let mut t = open("ANTENNA")?;
    let nant = a.antennas.len() as u64;
    t.add_rows(nant).map_err(e)?;
    let flat: Vec<f64> = a.antennas.iter().flatten().copied().collect();
    t.put_column("POSITION", 0, nant, &[3], &f64_bytes(&flat))
        .map_err(e)?;
    t.put_column("OFFSET", 0, nant, &[3], &f64_bytes(&vec![0.0; flat.len()]))
        .map_err(e)?;
    t.put_column(
        "DISH_DIAMETER",
        0,
        nant,
        &[],
        &f64_bytes(&vec![a.dish_diameter; a.antennas.len()]),
    )
    .map_err(e)?;
    let names: Vec<String> = (0..a.antennas.len()).map(|i| format!("m{i:03}")).collect();
    t.put_strings("NAME", 0, &names).map_err(e)?;
    t.put_strings("STATION", 0, &names).map_err(e)?;
    t.put_strings("TYPE", 0, &vec!["GROUND-BASED".to_string(); names.len()])
        .map_err(e)?;
    t.put_strings("MOUNT", 0, &vec!["ALT-AZ".to_string(); names.len()])
        .map_err(e)?;
    t.close().map_err(e)?;

    let mut t = open("OBSERVATION")?;
    t.add_rows(1).map_err(e)?;
    let (first, last) = (a.time[0], a.time[nrow - 1]);
    t.put_cell("TIME_RANGE", 0, &[2], &f64_bytes(&[first, last]))
        .map_err(e)?;
    t.put_strings("TELESCOPE_NAME", 0, &["MeerKAT".to_string()])
        .map_err(e)?;
    t.put_strings("OBSERVER", 0, &["rang".to_string()])
        .map_err(e)?;
    t.put_strings("PROJECT", 0, &["gemclean".to_string()])
        .map_err(e)?;
    t.put_strings("SCHEDULE_TYPE", 0, &[String::new()])
        .map_err(e)?;
    t.put_column("RELEASE_DATE", 0, 1, &[], &f64_bytes(&[0.0]))
        .map_err(e)?;
    t.put_column("FLAG_ROW", 0, 1, &[], &[0u8]).map_err(e)?;
    t.close().map_err(e)?;

    let mut t = open("POLARIZATION")?;
    t.add_rows(1).map_err(e)?;
    t.put_column("NUM_CORR", 0, 1, &[], &i32_bytes(&[4]))
        .map_err(e)?;
    t.put_cell("CORR_TYPE", 0, &[4], &i32_bytes(&[9, 10, 11, 12]))
        .map_err(e)?;
    t.put_cell(
        "CORR_PRODUCT",
        0,
        &[2, 4],
        &i32_bytes(&[0, 0, 0, 1, 1, 0, 1, 1]),
    )
    .map_err(e)?;
    t.close().map_err(e)?;

    let mut t = open("SPECTRAL_WINDOW")?;
    t.add_rows(1).map_err(e)?;
    let width = if nchan > 1 {
        a.freq[1] - a.freq[0]
    } else {
        1.0
    };
    let n = nchan as i64;
    t.put_column("NUM_CHAN", 0, 1, &[], &i32_bytes(&[nchan as i32]))
        .map_err(e)?;
    t.put_cell("CHAN_FREQ", 0, &[n], &f64_bytes(a.freq))
        .map_err(e)?;
    for name in ["CHAN_WIDTH", "EFFECTIVE_BW", "RESOLUTION"] {
        t.put_cell(name, 0, &[n], &f64_bytes(&vec![width; nchan]))
            .map_err(e)?;
    }
    t.put_column("REF_FREQUENCY", 0, 1, &[], &f64_bytes(&a.freq[..1]))
        .map_err(e)?;
    t.put_column(
        "TOTAL_BANDWIDTH",
        0,
        1,
        &[],
        &f64_bytes(&[width * nchan as f64]),
    )
    .map_err(e)?;
    t.put_column("MEAS_FREQ_REF", 0, 1, &[], &i32_bytes(&[5]))
        .map_err(e)?;
    t.put_strings("NAME", 0, &["SIM".to_string()]).map_err(e)?;
    t.close().map_err(e)?;

    let mut t = open("DATA_DESCRIPTION")?;
    t.add_rows(1).map_err(e)?;
    t.put_column("SPECTRAL_WINDOW_ID", 0, 1, &[], &i32_bytes(&[0]))
        .map_err(e)?;
    t.put_column("POLARIZATION_ID", 0, 1, &[], &i32_bytes(&[0]))
        .map_err(e)?;
    t.put_column("FLAG_ROW", 0, 1, &[], &[0u8]).map_err(e)?;
    t.close().map_err(e)?;

    let mut t = open("FIELD")?;
    t.add_rows(1).map_err(e)?;
    let dir = [a.phase_dir.0, a.phase_dir.1];
    for name in ["PHASE_DIR", "DELAY_DIR", "REFERENCE_DIR"] {
        t.put_cell(name, 0, &[2, 1], &f64_bytes(&dir)).map_err(e)?;
    }
    t.put_strings("NAME", 0, &["SIM".to_string()]).map_err(e)?;
    t.put_strings("CODE", 0, &[String::new()]).map_err(e)?;
    t.put_column("SOURCE_ID", 0, 1, &[], &i32_bytes(&[0]))
        .map_err(e)?;
    t.put_column("NUM_POLY", 0, 1, &[], &i32_bytes(&[0]))
        .map_err(e)?;
    t.put_column("TIME", 0, 1, &[], &f64_bytes(&a.time[..1]))
        .map_err(e)?;
    t.close().map_err(e)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn perturbation_is_bounded_seeded_and_chunk_independent() {
        // Issue #383.
        assert!(Perturbation::parse("x").is_err());
        assert!(Perturbation::parse("1,-1e-7").is_err());
        assert!(Perturbation::parse("1,nan").is_err());
        let p = Perturbation::parse("3, 1e-3").unwrap();
        assert_eq!(
            p,
            Perturbation {
                seed: 3,
                amplitude: 1e-3
            }
        );
        let (rows, cells) = (5usize, 6usize);
        let base: Vec<f32> = (0..rows * cells * 2).map(|i| 1.0 + i as f32).collect();
        let mut whole = base.clone();
        p.apply(&mut whole, 100, cells);
        let mut pieces = base.clone();
        for (r, row) in pieces.chunks_mut(2 * cells).enumerate() {
            p.apply(row, 100 + r as u64, cells);
        }
        assert_eq!(whole, pieces);
        assert_ne!(whole, base);
        for (a, b) in whole.as_chunks::<2>().0.iter().zip(base.as_chunks::<2>().0) {
            let d = ((a[0] - b[0]) as f64).hypot((a[1] - b[1]) as f64);
            assert!(d <= 1.5e-3 * (b[0] as f64).hypot(b[1] as f64) + 1e-6);
        }
        let mut other = base.clone();
        Perturbation {
            seed: 4,
            amplitude: 1e-3,
        }
        .apply(&mut other, 100, cells);
        assert_ne!(other, whole);
        let mut zero = base.clone();
        Perturbation {
            seed: 3,
            amplitude: 0.0,
        }
        .apply(&mut zero, 100, cells);
        assert_eq!(zero, base);
    }

    #[test]
    fn specsys_names_the_casacore_frequency_frames() {
        // Issue #525: MFrequency codes REST..CMB.
        let names: Vec<_> = (0..10).map(specsys_of).collect();
        assert_eq!(
            names,
            [
                None,
                Some("LSRK"),
                Some("LSRD"),
                Some("BARYCENT"),
                Some("GEOCENTR"),
                Some("TOPOCENT"),
                Some("GALACTOC"),
                Some("LOCALGRP"),
                Some("CMBDIPOL"),
                None
            ]
        );
    }

    #[test]
    fn simulated_ms_round_trips_through_the_reader() {
        let dir = std::env::temp_dir().join(format!("gemclean-ms-{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        let path = dir.join("t.ms");
        let (nrow, nchan) = (5usize, 3usize);
        let uvw: Vec<f64> = (0..3 * nrow).map(|i| i as f64 * 1.5 - 4.0).collect();
        let ant1 = vec![0, 0, 1, 2, 2];
        let ant2 = vec![1, 2, 2, 3, 2]; // the last is an autocorrelation
        let time = vec![5.0e9; nrow];
        let freq = vec![1.0e9, 1.1e9, 1.2e9];
        let mut data = vec![0.0f32; 2 * nrow * nchan * 4];
        let mut weight = vec![1.0f32; nrow * nchan * 4];
        for row in 0..nrow {
            for ch in 0..nchan {
                let cell = (row * nchan + ch) * 4;
                let v = (row * 10 + ch) as f32;
                data[2 * cell] = v; // XX real
                data[2 * cell + 1] = -v; // XX imaginary
                data[2 * (cell + 3)] = v + 2.0; // YY real
                data[2 * (cell + 3) + 1] = -v; // YY imaginary
                weight[cell] = 2.0;
                weight[cell + 3] = 3.0;
            }
        }
        let antennas = [[1.0, 2.0, 3.0]; 4];
        let phase_dir = (1.25, -0.5);
        write_ms(
            &path,
            &MsArrays {
                uvw: &uvw,
                antenna1: &ant1,
                antenna2: &ant2,
                time: &time,
                interval: 60.0,
                freq: &freq,
                data: &data,
                weight_spectrum: &weight,
                antennas: &antennas,
                dish_diameter: 13.5,
                phase_dir,
            },
        )
        .unwrap();
        let back = read_ms(&path, &Selection::default()).unwrap();
        assert_eq!(back.rows_total, 5);
        assert_eq!(back.rows(), 4, "the autocorrelation is not selected");
        assert_eq!(back.freq, freq);
        assert_eq!(back.correlations, [9, 10, 11, 12]);
        assert_eq!(back.phase_dir, phase_dir);
        assert!(back.weight_spectrum);
        assert_eq!(&back.uvw[..12], &uvw[..12]);
        for row in 0..4 {
            for ch in 0..nchan {
                let v = (row * 10 + ch) as f32;
                let got = back.vis[row * nchan + ch];
                assert_eq!((got.re, got.im), (v + 1.0, -v));
                assert_eq!(back.weight[row * nchan + ch], 8.0);
            }
        }
        // Natural weighting keeps the Stokes I weights of the grid's samples.
        let g = gridding_weights(&back, WeightClass::Natural, 64, 1e-3).unwrap();
        assert_eq!(g.count, 12);
        assert_eq!(g.total, 96.0);
        std::fs::remove_dir_all(&dir).unwrap();
    }

    /// Issue #440: chunks read on several threads give the bytes of one
    /// chunk read on one, with unselected rows inside a chunk, a chunk with
    /// no selected row and a short last chunk; so does the sink's path.
    /// 23 rows of 5 channels for the chunk tests: rows 6, 7 and 12 are
    /// autocorrelations (unselected).
    fn write_chunk_case(path: &Path) -> usize {
        let (nrow, nchan) = (23usize, 5usize);
        let uvw: Vec<f64> = (0..3 * nrow)
            .map(|i| (i as f64 * 0.37).sin() * 900.0)
            .collect();
        // Rows 6 and 7 (chunk 3 of two rows) and 12 are autocorrelations.
        let ant1: Vec<i32> = (0..nrow as i32).map(|r| r % 7).collect();
        let ant2: Vec<i32> = (0..nrow as i32)
            .map(|r| {
                if [6, 7, 12].contains(&r) {
                    r % 7
                } else {
                    r % 7 + 1
                }
            })
            .collect();
        let freq = vec![1.0e9, 1.05e9, 1.1e9, 1.15e9, 1.2e9];
        let data: Vec<f32> = (0..2 * nrow * nchan * 4)
            .map(|i| ((i * 7919) % 1013) as f32 * 0.01 - 5.0)
            .collect();
        let weight: Vec<f32> = (0..nrow * nchan * 4)
            .map(|i| 0.5 + ((i * 31) % 17) as f32 * 0.25)
            .collect();
        write_ms(
            path,
            &MsArrays {
                uvw: &uvw,
                antenna1: &ant1,
                antenna2: &ant2,
                time: &vec![5.0e9; nrow],
                interval: 8.0,
                freq: &freq,
                data: &data,
                weight_spectrum: &weight,
                antennas: &[[1.0, 2.0, 3.0]; 8],
                dish_diameter: 13.5,
                phase_dir: (1.0, -0.6),
            },
        )
        .unwrap();
        nrow
    }

    #[test]
    fn pending_reads_include_c_abi_and_joint_defaults() {
        use crate::aipsio::KeywordValue;
        use crate::ffi_ms::*;
        use crate::ms_write::TableWriter;
        use std::ffi::CString;
        use std::ptr;

        let dir = std::env::temp_dir().join(format!("snel-pending-{}", std::process::id()));
        std::fs::create_dir(&dir).unwrap();
        let path = dir.join("tiny.ms");
        let other = dir.join("clean.ms");
        write_chunk_case(&path);
        write_chunk_case(&other);
        let clean = Table::open(&path)
            .unwrap()
            .read_column("TIME", 0, 1)
            .unwrap();
        let json = serde_json::json!({
            "version":1, "nrows":23, "row_digest":"0".repeat(64),
            "attempts":[{"id":"A7","operation":"apply","columns":[
                {"name":"DATA","dtype":9,"shape":[4,5]},
                {"name":"CORRECTED_DATA","dtype":9,"shape":[4,5]}
            ]}]
        });
        let mut w = TableWriter::open(&path, 1, std::time::Duration::ZERO).unwrap();
        w.put_keyword(
            None,
            &["SNEL_PENDING"],
            KeywordValue::String(json.to_string()),
        )
        .unwrap();
        w.close().unwrap();
        assert!(
            has_column(&path, "CORRECTED_DATA")
                .unwrap_err()
                .contains("A7")
        );
        let joint = ConcatSource::open(&[other, path.clone()]).unwrap();
        assert!(
            joint
                .check_fallback("CORRECTED_DATA")
                .unwrap_err()
                .contains("tiny.ms")
        );
        assert!(joint.read("DATA", 23, 2).err().unwrap().contains("A7"));
        assert!(
            read_ms(&path, &Selection::default())
                .err()
                .unwrap()
                .contains("SNEL_PENDING")
        );

        let name = CString::new(path.to_str().unwrap()).unwrap();
        let mut handle = ptr::null_mut();
        let mut out = MsColumn {
            data: ptr::null_mut(),
            nbytes: 0,
            nrows: 0,
            ndim: 0,
            shape: [0; 8],
            dtype: 0,
            nstrings: 0,
        };
        // SAFETY: live path and handle, one owned result freed exactly once.
        unsafe {
            assert_eq!(snelkat_core_ms_open(name.as_ptr(), &mut handle), 0);
            assert_eq!(
                snelkat_core_ms_read(handle, c"TIME".as_ptr(), 0, 1, &mut out),
                0
            );
            assert_eq!(
                std::slice::from_raw_parts(out.data, out.nbytes),
                clean.bytes
            );
            snelkat_core_ms_free(&mut out);
            assert_eq!(
                snelkat_core_ms_read(handle, c"DATA".as_ptr(), 0, 1, &mut out),
                1
            );
            let mut msg = [0; 1024];
            let len = snelkat_core_ms_last_error(msg.as_mut_ptr(), msg.len());
            assert!(std::str::from_utf8(&msg[..len]).unwrap().contains("A7"));
            snelkat_core_ms_close(handle);
        }
        drop(joint);
        std::fs::remove_dir_all(&dir).unwrap();
    }

    #[test]
    fn silent_failure_truncated_weight_spectrum() {
        let dir = std::env::temp_dir().join(format!("snel-wspec-{}", std::process::id()));
        std::fs::create_dir(&dir).unwrap();
        let path = dir.join("tiny.ms");
        write_chunk_case(&path);
        let sel = Selection::default();
        let good = read_ms(&path, &sel).unwrap();
        assert!(good.weight_spectrum);
        let t = Table::open(&path).unwrap();
        let seq = t.columns[t.column("WEIGHT_SPECTRUM").unwrap()].manager_seq;
        drop(t);
        let tile = path.join(format!("table.f{seq}_TSM1"));
        assert!(tile.metadata().unwrap().len() > 0);
        std::fs::write(&tile, []).unwrap();
        let memory = read_ms(&path, &sel).unwrap_err();
        let reordered =
            read_ms_chunks(&path, &sel, &mut |_| panic!("unexpected chunk")).unwrap_err();
        std::fs::remove_dir_all(dir).unwrap();
        for error in [memory, reordered] {
            assert!(error.contains("WEIGHT_SPECTRUM"), "{error}");
            assert!(error.contains(&tile.display().to_string()), "{error}");
            assert!(error.contains("read of"), "{error}");
        }
    }

    /// Every bit of a read's rows: uvw, row flags, visibilities, weights.
    #[allow(clippy::type_complexity)]
    fn bits(d: &StokesI) -> (Vec<u64>, Vec<bool>, Vec<(u32, u32)>, Vec<u32>) {
        (
            d.uvw.iter().map(|x| x.to_bits()).collect(),
            d.flag_row.clone(),
            d.vis
                .iter()
                .map(|v| (v.re.to_bits(), v.im.to_bits()))
                .collect(),
            d.weight.iter().map(|x| x.to_bits()).collect(),
        )
    }

    /// The sink's chunks of `read_ms_sink` with `workers`, joined in the
    /// order received, and the number of chunks.
    fn sunk(path: &Path, sel: &Selection, workers: Option<usize>) -> (StokesI, usize) {
        let mut all = StokesI {
            uvw: Vec::new(),
            freq: Vec::new(),
            vis: Vec::new(),
            weight: Vec::new(),
            flag_row: Vec::new(),
            phase_dir: (0.0, 0.0),
            rows_total: 0,
            correlations: Vec::new(),
            weight_spectrum: false,
            nonfinite: NonFinite::default(),
        };
        let mut n = 0;
        let mut sink = |c: &StokesI| {
            all.uvw.extend_from_slice(&c.uvw);
            all.flag_row.extend_from_slice(&c.flag_row);
            all.vis.extend_from_slice(&c.vis);
            all.weight.extend_from_slice(&c.weight);
            n += 1;
            Ok(())
        };
        let head = read_ms_sink(path, sel, Some(&mut sink), workers).unwrap();
        assert_eq!(head.rows(), 0);
        (all, n)
    }

    #[test]
    fn parallel_chunks_equal_one_chunk_and_the_sink() {
        let dir = std::env::temp_dir().join(format!("gemclean-chunks-{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        let path = dir.join("t.ms");
        let nrow = write_chunk_case(&path);
        let one = read_ms(
            &path,
            &Selection {
                chunk_rows: 1000,
                ..Selection::default()
            },
        )
        .unwrap();
        assert_eq!(one.rows(), nrow - 3);
        let small = Selection {
            chunk_rows: 2,
            ..Selection::default()
        };
        for threads in [1, 4] {
            let pool = rayon::ThreadPoolBuilder::new()
                .num_threads(threads)
                .build()
                .unwrap();
            let many = pool
                .install(|| read_ms_sink(&path, &small, None, Some(threads)))
                .unwrap();
            assert_eq!(bits(&many), bits(&one), "{threads} threads");
            // The default workers in this pool: the output is a few kB, so
            // the floor (issue #453) sets them, `threads` of them.
            let cells = 2 * one.freq.len() * one.correlations.len() * 8;
            assert_eq!(read_workers(cells, one.vis.len() * 12, threads), threads);
            let floor = pool.install(|| read_ms(&path, &small)).unwrap();
            assert_eq!(bits(&floor), bits(&one), "{threads} threads, the floor");
        }
        let mut got = StokesI {
            uvw: Vec::new(),
            vis: Vec::new(),
            weight: Vec::new(),
            flag_row: Vec::new(),
            ..one.clone()
        };
        let mut sink = |c: &StokesI| {
            got.uvw.extend_from_slice(&c.uvw);
            got.flag_row.extend_from_slice(&c.flag_row);
            got.vis.extend_from_slice(&c.vis);
            got.weight.extend_from_slice(&c.weight);
            Ok(())
        };
        assert_eq!(
            bits(&read_ms(&path, &small).unwrap()),
            bits(&one),
            "the default workers"
        );
        let head = read_ms_chunks(&path, &small, &mut sink).unwrap();
        assert_eq!(head.rows(), 0);
        assert_eq!(bits(&got), bits(&one));
        std::fs::remove_dir_all(&dir).unwrap();
    }

    /// Issue #447: `-reorder`'s read on several threads hands the sink the
    /// rows of the serial read, bit for bit and in row order, in smaller
    /// ranges; ranges with no selected row are skipped, and an error ends
    /// the read after the rows before it.
    #[test]
    fn parallel_reorder_equals_the_serial_sink() {
        let dir = std::env::temp_dir().join(format!("gemclean-reorder-{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        let path = dir.join("t.ms");
        let nrow = write_chunk_case(&path);
        for chunk_rows in [2, 5, 1000] {
            let sel = Selection {
                chunk_rows,
                ..Selection::default()
            };
            let (serial, n_serial) = sunk(&path, &sel, Some(1));
            assert_eq!(serial.rows(), nrow - 3);
            // Chunk 3 of two rows holds only autocorrelations.
            let chunks = match chunk_rows {
                2 => 11,
                5 => 5,
                _ => 1,
            };
            assert_eq!(n_serial, chunks);
            for threads in [1, 2, 4] {
                let pool = rayon::ThreadPoolBuilder::new()
                    .num_threads(threads)
                    .build()
                    .unwrap();
                for workers in [2, 3, 4, 8] {
                    let (par, n) = pool.install(|| sunk(&path, &sel, Some(workers)));
                    assert_eq!(
                        bits(&par),
                        bits(&serial),
                        "chunks of {chunk_rows}, {threads} threads, {workers} workers"
                    );
                    // The ranges are smaller than the chunks: the parallel
                    // path ran.
                    assert!(n > n_serial, "{n} ranges, {n_serial} chunks");
                }
                // The default: a chunk of a few rows gets one worker, the
                // serial loop.
                let (def, n) = pool.install(|| sunk(&path, &sel, None));
                assert_eq!(bits(&def), bits(&serial));
                assert_eq!(n, n_serial);
            }
        }
        // The first error in row order, after the rows before it.
        let sel = Selection {
            chunk_rows: 6,
            ..Selection::default()
        };
        let pool = rayon::ThreadPoolBuilder::new()
            .num_threads(4)
            .build()
            .unwrap();
        for workers in [None, Some(1), Some(4)] {
            let mut rows = 0;
            let mut calls = 0;
            let mut sink = |c: &StokesI| {
                calls += 1;
                if calls == 3 {
                    return Err(format!("stop at {rows}"));
                }
                rows += c.rows();
                Ok(())
            };
            let e = pool
                .install(|| read_ms_sink(&path, &sel, Some(&mut sink), workers))
                .unwrap_err();
            assert!(e.starts_with("stop at "), "{e}");
            assert_eq!(calls, 3);
        }
        std::fs::remove_dir_all(&dir).unwrap();
    }

    /// Issue #465: one pass forming every polarisation hands the sink, for
    /// each polarisation, the bits of a read of that polarisation alone, in
    /// the same ranges; serial and parallel, and an error ends the read
    /// after the ranges before it.
    #[test]
    fn one_pass_of_every_polarisation_equals_a_read_of_each() {
        let dir = std::env::temp_dir().join(format!("gemclean-pols-{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        let path = dir.join("t.ms");
        write_chunk_case(&path);
        let pols = [Pol::I, Pol::Q, Pol::U, Pol::V];
        let empty = |head: &StokesI| StokesI {
            uvw: Vec::new(),
            vis: Vec::new(),
            weight: Vec::new(),
            flag_row: Vec::new(),
            ..head.clone()
        };
        for chunk_rows in [2, 5, 1000] {
            let sel = Selection {
                chunk_rows,
                ..Selection::default()
            };
            for threads in [1, 2, 4] {
                let pool = rayon::ThreadPoolBuilder::new()
                    .num_threads(threads)
                    .build()
                    .unwrap();
                for workers in [None, Some(1), Some(2), Some(3), Some(8)] {
                    let alone: Vec<(StokesI, usize)> = pols
                        .iter()
                        .map(|&p| {
                            let s = Selection {
                                polarization: p,
                                ..sel.clone()
                            };
                            pool.install(|| sunk(&path, &s, workers))
                        })
                        .collect();
                    let mut got: Vec<StokesI> = alone.iter().map(|(d, _)| empty(d)).collect();
                    let mut n = 0;
                    let mut sink = |cs: &[StokesI]| {
                        assert_eq!(cs.len(), pols.len());
                        for (g, c) in got.iter_mut().zip(cs) {
                            assert_eq!(c.rows(), cs[0].rows());
                            g.uvw.extend_from_slice(&c.uvw);
                            g.flag_row.extend_from_slice(&c.flag_row);
                            g.vis.extend_from_slice(&c.vis);
                            g.weight.extend_from_slice(&c.weight);
                        }
                        n += 1;
                        Ok(())
                    };
                    let head = pool
                        .install(|| read_pols_sink(&path, &sel, &pols, &mut sink, workers))
                        .unwrap();
                    assert_eq!(head.rows(), 0);
                    for (p, ((one, n_one), g)) in alone.iter().zip(&got).enumerate() {
                        assert!(one.rows() > 0);
                        assert_eq!(
                            bits(g),
                            bits(one),
                            "pol {p}, chunks of {chunk_rows}, {threads} threads, {workers:?}"
                        );
                        assert_eq!(n, *n_one, "the same ranges");
                    }
                }
            }
        }
        // Stokes Q differs from I: the test compares formed values.
        let q = sunk(
            &path,
            &Selection {
                polarization: Pol::Q,
                ..Selection::default()
            },
            Some(1),
        )
        .0;
        let i = sunk(&path, &Selection::default(), Some(1)).0;
        assert_ne!(bits(&q).2, bits(&i).2);
        // The first error in row order, after the ranges before it.
        let sel = Selection {
            chunk_rows: 6,
            ..Selection::default()
        };
        let pool = rayon::ThreadPoolBuilder::new()
            .num_threads(4)
            .build()
            .unwrap();
        for workers in [None, Some(1), Some(4)] {
            let mut calls = 0;
            let mut sink = |_: &[StokesI]| {
                calls += 1;
                if calls == 3 {
                    return Err("stop".to_string());
                }
                Ok(())
            };
            let e = pool
                .install(|| read_pols_sink(&path, &sel, &pols, &mut sink, workers))
                .unwrap_err();
            assert_eq!(e, "stop");
            assert_eq!(calls, 3);
        }
        std::fs::remove_dir_all(&dir).unwrap();
    }

    #[test]
    fn reorder_workers_follow_the_chunk_and_the_pool() {
        // dev-smoke and the memory test: chunks of 20,000 rows.
        assert_eq!(reorder_workers(20_000, 8), 8);
        assert_eq!(reorder_workers(20_000, 2), 2);
        assert_eq!(reorder_workers(20_000, 64), 39);
        // At least 256 rows per range: a chunk of 1,024 rows gets two.
        assert_eq!(reorder_workers(1_024, 8), 2);
        assert_eq!(reorder_workers(511, 8), 1);
        assert_eq!(reorder_workers(0, 0), 1);
    }

    #[test]
    fn f32_cells_are_the_bits_of_the_bytes() {
        // Issue #464: aligned bytes are read in place, others converted; both
        // give f32::from_ne_bytes's bits, and writes through either land.
        let values: Vec<f32> = vec![1.5, -0.0, f32::NAN, f32::MIN_POSITIVE / 2.0, 3e38];
        let bytes: Vec<u8> = values.iter().flat_map(|v| v.to_ne_bytes()).collect();
        let bits = |c: &[f32]| c.iter().map(|v| v.to_bits()).collect::<Vec<_>>();
        let want: Vec<u32> = values.iter().map(|v| v.to_bits()).collect();
        let mut raw = F32Cells::new(bytes.clone());
        assert!(matches!(raw, F32Cells::Raw(_)) || bytes.as_ptr().align_offset(4) != 0);
        assert_eq!(bits(&raw), want);
        raw[1] = 2.0;
        assert_eq!(raw[1], 2.0);
        // A length that is not a multiple of four is converted, cut (the
        // path misaligned bytes take; the allocator does not hand those out).
        let cut = F32Cells::new(bytes[..bytes.len() - 1].to_vec());
        assert!(matches!(cut, F32Cells::Owned(_)));
        assert_eq!(bits(&cut), want[..want.len() - 1]);
    }

    /// Issue #489: the in-memory read split into ranges shorter than a
    /// chunk, formed several at once, gives the one-chunk read's bits,
    /// with ranges of unselected rows only and a short last range.
    #[test]
    fn ranges_of_a_chunk_equal_one_chunk() {
        let dir = std::env::temp_dir().join(format!("gemclean-ranges-{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        let path = dir.join("t.ms");
        write_chunk_case(&path);
        let whole = Selection {
            chunk_rows: 1000,
            ..Selection::default()
        };
        let one = read_ms(&path, &whole).unwrap();
        for chunk_rows in [6, 1000] {
            let sel = Selection {
                chunk_rows,
                ..Selection::default()
            };
            for threads in [1, 2, 4] {
                let pool = rayon::ThreadPoolBuilder::new()
                    .num_threads(threads)
                    .build()
                    .unwrap();
                for range in [1, 2, 4, 5, 7] {
                    let got = pool
                        .install(|| read_in_memory(&path, &sel, Some((threads, range))))
                        .unwrap();
                    assert_eq!(
                        bits(&got),
                        bits(&one),
                        "chunks of {chunk_rows}, ranges of {range}, {threads} threads"
                    );
                }
            }
        }
        std::fs::remove_dir_all(&dir).unwrap();
    }

    #[test]
    fn read_ranges_split_the_chunks_only_for_the_floor() {
        let mb = 1usize << 20;
        // dev-smoke: one 164 MB chunk by the output, four workers by the
        // floor: four ranges of 5,000 rows.
        let (chunk, out) = (20_000 * 256 * 4 * 8, 151_200 * 256 * 12);
        assert_eq!(read_workers(chunk, out, 8), 4);
        assert_eq!(read_ranges(20_000, 4, chunk, out, 8), 5_000);
        // The memory test's case at -j 2: two workers, ranges of half a chunk.
        let (chunk, out) = (20_000 * 128 * 4 * 8, 33_120 * 128 * 12);
        assert_eq!(read_workers(chunk, out, 2), 2);
        assert_eq!(read_ranges(20_000, 2, chunk, out, 2), 10_000);
        // The output's rule sets the workers: whole chunks (D, dev-img-3k).
        assert_eq!(read_ranges(20_000, 8, 256 * mb, 43_000 * mb, 16), 20_000);
        assert_eq!(read_ranges(20_000, 6, 256 * mb, 5_150 * mb, 8), 20_000);
        assert_eq!(read_ranges(20_000, 13, 100 * mb, 4_000 * mb, 16), 20_000);
        // Two chunks by the output, four by the floor: half chunks.
        assert_eq!(read_ranges(20_000, 4, 100 * mb, 600 * mb, 16), 10_000);
        // One worker, and never under REORDER_RANGE_ROWS (or the chunk).
        assert_eq!(read_ranges(20_000, 1, 256 * mb, mb, 1), 20_000);
        assert_eq!(read_ranges(600, 4, 256 * mb, mb, 16), 256);
        assert_eq!(read_ranges(100, 4, 256 * mb, mb, 16), 100);
    }

    #[test]
    fn read_workers_follow_the_budget_the_output_and_the_pool() {
        let mb = 1usize << 20;
        // D: 256 MB chunks, 43 GB out, 16 threads: the 2 GiB budget, 8.
        assert_eq!(read_workers(256 * mb, 43_000 * mb, 16), 8);
        assert_eq!(read_workers(256 * mb, 43_000 * mb, 4), 4);
        // dev-img-3k: 256 MiB chunks, 5.4 GB out: the output's bound, 6,
        // above the floor.
        assert_eq!(read_workers(256 * mb, 5_150 * mb, 8), 6);
        // A small output: as many chunks as three times its size allows,
        // but not fewer than the floor.
        assert_eq!(read_workers(100 * mb, 4_000 * mb, 16), 13);
        assert_eq!(read_workers(100 * mb, 1_000 * mb, 16), 4);
        // The floor (issue #453). dev-smoke: 20,000 rows x 256 channels x 4
        // correlations, 156 MiB chunks, 0.46 GB out: one chunk by the output,
        // four by the floor.
        assert_eq!(read_workers(20_000 * 256 * 4 * 8, 151_200 * 256 * 12, 8), 4);
        assert_eq!(read_workers(256 * mb, mb, 16), 4);
        // ... at most the pool's threads,
        assert_eq!(read_workers(256 * mb, mb, 2), 2);
        assert_eq!(read_workers(256 * mb, mb, 1), 1);
        // ... and at most 1 GiB of cells: two 512 MiB chunks, none of
        // 1.5 GiB (one, as for any size).
        assert_eq!(read_workers(512 * mb, mb, 16), 2);
        assert_eq!(read_workers(1536 * mb, mb, 16), 1);
        // At least one chunk, whatever the sizes.
        assert_eq!(read_workers(4096 * mb, mb, 16), 1);
        assert_eq!(read_workers(0, 0, 0), 1);
    }

    /// FLAG_ROW (research/ts-p1.md 14.1): a row with FLAG_ROW set and its
    /// cells unflagged weighs nothing in the gridding and stays out of the
    /// weight grid, so uniform weights equal those of the data without it.
    #[test]
    fn flag_row_rows_are_left_out_of_gridding_and_the_weight_grid() {
        let dir = std::env::temp_dir().join(format!("gemclean-flagrow-{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        let path = dir.join("t.ms");
        let (nrow, nchan) = (6usize, 2usize);
        // Rows 1 and 4 share their uv cell (and 0 and 3, 2 and 5).
        let uvw: Vec<f64> = (0..nrow)
            .flat_map(|r| {
                [
                    40.0 * (r % 3) as f64 + 7.0,
                    25.0 * (r % 3) as f64 + 3.0,
                    0.0,
                ]
            })
            .collect();
        let ant1 = vec![0, 0, 0, 1, 1, 2];
        let ant2 = vec![1, 2, 3, 2, 3, 3];
        let freq = vec![1.0e9, 1.2e9];
        let data = vec![1.0f32; 2 * nrow * nchan * 4];
        let weight = vec![1.0f32; nrow * nchan * 4];
        write_ms(
            &path,
            &MsArrays {
                uvw: &uvw,
                antenna1: &ant1,
                antenna2: &ant2,
                time: &[5.0e9; 6],
                interval: 8.0,
                freq: &freq,
                data: &data,
                weight_spectrum: &weight,
                antennas: &[[1.0, 2.0, 3.0]; 4],
                dish_diameter: 13.5,
                phase_dir: (1.0, -0.6),
            },
        )
        .unwrap();
        let all = read_ms(&path, &Selection::default()).unwrap();
        std::fs::remove_dir_all(&dir).unwrap();
        let mut flagged = all.clone();
        flagged.flag_row[1] = true;
        let natural = gridding_weights(&flagged, WeightClass::Natural, 64, 1e-3).unwrap();
        assert_eq!(natural.count, ((nrow - 1) * nchan) as u64);
        assert!(natural.weights[nchan..2 * nchan].iter().all(|&g| g == 0.0));
        // The same row with zero Stokes I weight: the uniform weights agree.
        let mut zeroed = flagged.clone();
        zeroed.weight[nchan..2 * nchan].fill(0.0);
        let a = gridding_weights(&flagged, WeightClass::Uniform, 64, 1e-3).unwrap();
        let b = gridding_weights(&zeroed, WeightClass::Uniform, 64, 1e-3).unwrap();
        assert_eq!(a.weights, b.weights);
        // Without FLAG_ROW the row counts in its cell and halves row 4's weight.
        let c = gridding_weights(&all, WeightClass::Uniform, 64, 1e-3).unwrap();
        let row4 = 4 * nchan..5 * nchan;
        assert_ne!(c.weights[row4.clone()], a.weights[row4]);
        let none = UvTapers::default();
        let p12 = gridding_weights_tapered(
            &all,
            WeightClass::Uniform,
            64,
            1e-3,
            &none,
            1.2,
            GridOptions::default(),
        );
        assert_eq!(p12.unwrap().weights, c.weights);
    }

    /// Issue #381: a row whose UVW is not finite is flagged (FLAG_ROW, zero
    /// weights, uvw 0, so no NaN reaches the gridders), and a cell whose
    /// weight is not finite weighs 0 (WSClean multiplies it unchecked; one
    /// NaN XX weight gave a NaN Stokes I weight, and a NaN or infinite YY
    /// weight was hidden by the min and the XX weight used). Non-finite
    /// DATA was already weighted 0 (WSClean's `ExtractWeights`) and is now
    /// counted. The other rows and cells keep their bits, on every read path.
    #[test]
    fn non_finite_uvw_and_weights_are_flagged_and_counted() {
        let dir = std::env::temp_dir().join(format!("gemclean-nonfinite-{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        let clean = dir.join("clean.ms");
        let dirty = dir.join("dirty.ms");
        let (nrow, nchan) = (6usize, 3usize);
        let uvw: Vec<f64> = (0..3 * nrow).map(|i| i as f64 * 11.0 - 40.0).collect();
        let ant1 = vec![0, 0, 0, 1, 1, 2];
        let ant2 = vec![1, 2, 3, 2, 3, 3];
        let freq = vec![1.0e9, 1.1e9, 1.2e9];
        let data: Vec<f32> = (0..2 * nrow * nchan * 4)
            .map(|i| ((i * 37) % 101) as f32 * 0.1 - 3.0)
            .collect();
        let weight: Vec<f32> = (0..nrow * nchan * 4)
            .map(|i| 0.5 + ((i * 13) % 7) as f32 * 0.25)
            .collect();
        let write = |path: &Path, uvw: &[f64], data: &[f32], weight: &[f32]| {
            write_ms(
                path,
                &MsArrays {
                    uvw,
                    antenna1: &ant1,
                    antenna2: &ant2,
                    time: &[5.0e9; 6],
                    interval: 8.0,
                    freq: &freq,
                    data,
                    weight_spectrum: weight,
                    antennas: &[[1.0, 2.0, 3.0]; 4],
                    dish_diameter: 13.5,
                    phase_dir: (1.0, -0.6),
                },
            )
            .unwrap()
        };
        write(&clean, &uvw, &data, &weight);
        let (mut u2, mut d2, mut w2) = (uvw.clone(), data.clone(), weight.clone());
        u2[5] = f64::NAN; // row 1: w is NaN
        u2[3 * 4] = f64::INFINITY; // row 4: u is infinite
        let cell = |row: usize, ch: usize, corr: usize| (row * nchan + ch) * 4 + corr;
        w2[cell(2, 0, 0)] = f32::NAN; // XX weight
        w2[cell(3, 1, 3)] = f32::INFINITY; // YY weight
        w2[cell(5, 2, 1)] = f32::NAN; // XY weight: not in Stokes I, still counted
        d2[2 * cell(0, 2, 3)] = f32::NAN; // YY data
        d2[2 * cell(5, 0, 0) + 1] = f32::NEG_INFINITY; // XX data
        write(&dirty, &u2, &d2, &w2);
        let want = read_ms(&clean, &Selection::default()).unwrap();
        let got = read_ms(&dirty, &Selection::default()).unwrap();
        assert_eq!(
            got.nonfinite,
            NonFinite {
                uvw_rows: 2,
                data_cells: 2,
                weight_cells: 3
            }
        );
        assert_eq!(want.nonfinite, NonFinite::default());
        assert_eq!(got.flag_row, [false, true, false, false, true, false]);
        let changed = |row: usize, ch: usize| {
            [1, 4].contains(&row) || [(2, 0), (3, 1), (0, 2), (5, 0)].contains(&(row, ch))
        };
        for row in 0..nrow {
            let u = &got.uvw[3 * row..3 * row + 3];
            if [1, 4].contains(&row) {
                assert_eq!(u, [0.0; 3]);
            } else {
                assert_eq!(u, &want.uvw[3 * row..3 * row + 3]);
            }
            for ch in 0..nchan {
                let k = row * nchan + ch;
                assert!(got.weight[k].is_finite() && got.vis[k].re.is_finite());
                if changed(row, ch) {
                    assert_eq!(got.weight[k], 0.0, "row {row} channel {ch}");
                } else {
                    assert_eq!(got.weight[k].to_bits(), want.weight[k].to_bits());
                    assert_eq!(got.vis[k], want.vis[k]);
                }
            }
        }
        // The sink's path and a one-pass read of several polarisations
        // count and flag the same.
        let (sunk_rows, _) = sunk(&dirty, &Selection::default(), Some(2));
        assert_eq!(bits(&sunk_rows), bits(&got));
        let pols = [Pol::I, Pol::Q];
        let mut parts: Vec<StokesI> = Vec::new();
        let mut sink = |c: &[StokesI]| {
            parts.extend(c.iter().cloned());
            Ok(())
        };
        let head = read_ms_chunks_pols(&dirty, &Selection::default(), &pols, &mut sink).unwrap();
        assert_eq!(head.nonfinite, got.nonfinite);
        assert_eq!(parts.len(), 2, "one range");
        let q = &parts[1];
        assert_eq!(q.flag_row, got.flag_row);
        assert_eq!(q.weight[nchan..2 * nchan], [0.0; 3]);
        assert_eq!(q.weight[2 * nchan], 0.0, "the NaN XX weight");
        let text = nonfinite_warning(&dirty, &got.nonfinite).unwrap();
        assert!(text.contains("2 rows with non-finite UVW"), "{text}");
        assert!(nonfinite_warning(&clean, &want.nonfinite).is_none());
        std::fs::remove_dir_all(&dir).unwrap();
    }

    #[test]
    fn padding_sets_the_uv_cell_of_the_weight_grid() {
        // flux-gap-65 follow-up 2: WSClean's -padding sizes the weight grid.
        // 64 px at 1e-3 rad: cells of 1/(80e-3) = 12.5 wavelengths at padding
        // 1.2 (80 cells) and 1/(84e-3) = 11.9 at 1.3 (84 cells). u = 1 and
        // u = 12 wavelengths share a cell at 1.2 and not at 1.3.
        let freq = 1.0e9;
        let lambda = SPEED_OF_LIGHT / freq;
        let data = StokesI {
            uvw: vec![1.0 * lambda, 0.0, 0.0, 12.0 * lambda, 0.0, 0.0],
            freq: vec![freq],
            vis: vec![Complex::new(1.0, 0.0); 2],
            weight: vec![1.0; 2],
            flag_row: vec![false; 2],
            phase_dir: (0.0, 0.0),
            rows_total: 2,
            correlations: vec![9, 10, 11, 12],
            weight_spectrum: true,
            nonfinite: Default::default(),
        };
        let none = UvTapers::default();
        let p12 = gridding_weights_tapered(
            &data,
            WeightClass::Uniform,
            64,
            1e-3,
            &none,
            1.2,
            GridOptions::default(),
        )
        .unwrap();
        let p13 = gridding_weights_tapered(
            &data,
            WeightClass::Uniform,
            64,
            1e-3,
            &none,
            1.3,
            GridOptions::default(),
        )
        .unwrap();
        assert_eq!((p12.padded, p13.padded), (80, 84));
        let def = gridding_weights(&data, WeightClass::Uniform, 64, 1e-3).unwrap();
        assert_eq!(def.weights, p12.weights);
        assert_eq!(p12.weights[0], p12.weights[1]);
        assert!(
            p13.weights[0] > p12.weights[0],
            "{:?} {:?}",
            p13.weights,
            p12.weights
        );
    }

    #[test]
    fn stokes_cell_equals_the_weights_port() {
        let mut state = 7u64;
        let mut next = || {
            state ^= state << 13;
            state ^= state >> 7;
            state ^= state << 17;
            (state >> 40) as f32 / (1u64 << 24) as f32
        };
        let ncell = 200;
        let mut data: Vec<f32> = (0..8 * ncell).map(|_| next() - 0.5).collect();
        let weights: Vec<f32> = (0..4 * ncell).map(|_| next()).collect();
        let flags: Vec<u8> = (0..4 * ncell).map(|_| u8::from(next() < 0.1)).collect();
        data[8 * 5] = f32::NAN;
        data[8 * 9 + 7] = f32::INFINITY;
        let (vis, w) =
            crate::weights::stokes_i_from_linear(&data, &weights, &flags, ncell).unwrap();
        for cell in 0..ncell {
            let (v, wt) = stokes_cell(
                &data[8 * cell..8 * cell + 8],
                &weights[4 * cell..4 * cell + 4],
                &flags[4 * cell..4 * cell + 4],
                0,
                3,
            );
            assert_eq!(v.0.to_bits(), vis[2 * cell].to_bits());
            assert_eq!(v.1.to_bits(), vis[2 * cell + 1].to_bits());
            assert_eq!(wt.to_bits(), w[cell].to_bits());
        }
        assert_eq!(parallel_hands(&[9, 10, 11, 12]).unwrap(), (0, 3));
        assert_eq!(parallel_hands(&[5, 8]).unwrap(), (0, 1));
        assert_eq!(parallel_hands(&[1]).unwrap(), (0, 0));
        assert!(parallel_hands(&[10, 11]).is_err());
    }
}
