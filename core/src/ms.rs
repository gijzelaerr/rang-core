// SPDX-License-Identifier: GPL-3.0-or-later
//! Read-only reader for casacore tables (research/core-e-ms-reader.md).
//!
//! Copyright (C) 2026 Gijs Molenaar. Licensed under the GNU General Public
//! License, version 3 or (at your option) any later version; see `LICENSE`.
//!
//! Reads `table.dat` and the StandardStMan, IncrementalStMan,
//! TiledShapeStMan, TiledColumnStMan and TiledCellStMan files of a casacore table as the
//! MeerKAT Measurement Sets in `outputs/` use them. The on-disk format was
//! read from the casacore 3.8.1 sources listed in the research file; nothing
//! is copied from casacore (LGPL-2.1-or-later). Scope: scalar, direct-array
//! and indirect-array columns of the numeric, boolean and string types
//! (StandardStMan's indirect string arrays live in its string buckets,
//! research/feed-poltype-read.md), returned as native bytes in casacore's Fortran cell order.
//! IncrementalStMan reads scalars, strings, Direct and indirect arrays,
//! and refuses per column (research/msv2-edge-cases.md, R1 to R3). Outside the
//! scope, refused with an error: other storage managers (TiledDataStMan,
//! adios2, Dysco), MultiFile tables and big-endian hosts.

use std::collections::HashMap;
use std::fmt;
use std::fs::File;
use std::io::{Read, Seek, SeekFrom};
use std::path::{Path, PathBuf};

use rayon::prelude::*;

pub const MAGIC: u32 = 0xbebe_bebe;
/// Buckets of StandardStMan and IncrementalStMan files start after a header.
pub const BUCKET_START: u64 = 512;
/// Tiles kept in memory during one column read (DATA tiles are 1 MiB here):
/// at least this many, or twice the tiles a row band of the read region
/// spans when that is more, up to [`TILE_CACHE_BYTES`] (issue #242).
const TILE_CACHE: usize = 64;
/// The byte cap on a larger tile cache (issue #242).
const TILE_CACHE_BYTES: usize = 512 << 20;

/// Tiles read from disk by the tiled readers since the process started
/// (issue #242): a diagnostic of read amplification.
static TILE_READS: std::sync::atomic::AtomicU64 = std::sync::atomic::AtomicU64::new(0);

/// The number of tiles the tiled readers have read so far (issue #242).
pub fn tile_reads() -> u64 {
    TILE_READS.load(std::sync::atomic::Ordering::Relaxed)
}

/// The tile cache's capacity for a read region that spans `band_tiles`
/// tiles per row band of `bucket_size`-byte tiles (issue #242).
fn tile_cache_capacity(band_tiles: usize, bucket_size: usize) -> usize {
    let by_bytes = TILE_CACHE_BYTES / bucket_size.max(1);
    TILE_CACHE.max((2 * band_tiles).min(by_bytes))
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct MsError(pub String);

impl fmt::Display for MsError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(&self.0)
    }
}

impl std::error::Error for MsError {}

impl From<std::io::Error> for MsError {
    fn from(e: std::io::Error) -> Self {
        MsError(format!("io: {e}"))
    }
}

pub type Result<T> = std::result::Result<T, MsError>;

/// `open_data` (a kept handle's clone inside `with_open_files`) with the
/// path in the error (issue #497: a bare "os error 2"
/// did not say which of a table's files was missing).
fn open_path(path: &Path) -> Result<File> {
    open_data(path).map_err(|e| MsError(format!("{}: {e}", path.display())))
}

/// `std::fs::read` with the path in the error (issue #497).
fn read_path(path: &Path) -> Result<Vec<u8>> {
    std::fs::read(path).map_err(|e| MsError(format!("{}: {e}", path.display())))
}

fn err<T>(message: impl Into<String>) -> Result<T> {
    Err(MsError(message.into()))
}

/// The rows one thread reads of a tiled column (hypercube and position of
/// each) and the output they fill.
type ReadPiece<'a> = (&'a [(usize, i64)], &'a mut [u8]);

/// The least bytes of output per thread when a read of a tiled column is
/// split (#637); the last thread gets what is left, which may be less. A read
/// of less than twice this stays on the calling thread.
const READ_PIECE_BYTES: usize = 4 << 20;

/// The most threads one read of a tiled column uses (#637): the copies share
/// the memory bandwidth, and 16 threads took twice the CPU time of 4 for the
/// same wall time (glacier, `research/results/reader-637`).
const READ_THREADS: usize = 4;

/// The most bytes between the pieces of a tile that one read takes along
/// into a scratch buffer (#637); a longer way to the next piece starts
/// another read. The buffer then stays small whatever tile a header claims.
const READ_GAP_BYTES: usize = 4 << 20;

/// A run of a tile's bytes or bits and its place in the output: `(src, dst,
/// n)` of `read_pieces`.
type TilePiece = (usize, usize, usize);

/// The leading pieces of `pieces` with at most `limit` units between them,
/// and the rest.
fn near_pieces(pieces: &[TilePiece], limit: usize) -> (&[TilePiece], &[TilePiece]) {
    let mut gaps = 0usize;
    for (i, w) in pieces.windows(2).enumerate() {
        gaps = gaps.saturating_add(w[1].0.saturating_sub(w[0].0 + w[0].2));
        if gaps > limit {
            return pieces.split_at(i + 1);
        }
    }
    (pieces, &[])
}

/// The process recorded by `note_process`.
static LOADED_IN: std::sync::OnceLock<u32> = std::sync::OnceLock::new();

/// Record the process, for `forked`. The Python extension calls this when it
/// loads. A Rust program that forks must call it before the fork: a child in
/// which `forked` is asked first would record itself.
pub fn note_process() {
    LOADED_IN.get_or_init(std::process::id);
}

/// Whether this is a child forked after `note_process` (#637). A
/// fork copies rayon's pool without its threads, so work given to it there
/// is never done. Table I/O worked in such children before it used threads;
/// it stays on the calling thread there.
pub(crate) fn forked() -> bool {
    *LOADED_IN.get_or_init(std::process::id) != std::process::id()
}

/// casacore `DataType` codes (casa/Utilities/DataType.h) that a column can hold.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum DataType {
    Bool,
    Char,
    UChar,
    Short,
    UShort,
    Int,
    UInt,
    Float,
    Double,
    Complex,
    DComplex,
    Str,
    Int64,
}

impl DataType {
    pub fn from_code(code: i32) -> Result<Self> {
        Ok(match code {
            0 => Self::Bool,
            1 => Self::Char,
            2 => Self::UChar,
            3 => Self::Short,
            4 => Self::UShort,
            5 => Self::Int,
            6 => Self::UInt,
            7 => Self::Float,
            8 => Self::Double,
            9 => Self::Complex,
            10 => Self::DComplex,
            11 => Self::Str,
            29 => Self::Int64,
            other => return err(format!("unsupported column data type code {other}")),
        })
    }

    pub fn code(self) -> i32 {
        match self {
            Self::Bool => 0,
            Self::Char => 1,
            Self::UChar => 2,
            Self::Short => 3,
            Self::UShort => 4,
            Self::Int => 5,
            Self::UInt => 6,
            Self::Float => 7,
            Self::Double => 8,
            Self::Complex => 9,
            Self::DComplex => 10,
            Self::Str => 11,
            Self::Int64 => 29,
        }
    }

    /// NumPy dtype name of the native representation; booleans are one byte.
    pub fn numpy(self) -> &'static str {
        match self {
            Self::Bool => "bool",
            Self::Char => "int8",
            Self::UChar => "uint8",
            Self::Short => "int16",
            Self::UShort => "uint16",
            Self::Int => "int32",
            Self::UInt => "uint32",
            Self::Float => "float32",
            Self::Double => "float64",
            Self::Complex => "complex64",
            Self::DComplex => "complex128",
            Self::Str => "str",
            Self::Int64 => "int64",
        }
    }

    /// Bytes of one value in the canonical (and native) format; 0 for
    /// booleans, which are bit packed on disk, and for strings.
    pub fn size(self) -> usize {
        match self {
            Self::Bool | Self::Str => 0,
            Self::Char | Self::UChar => 1,
            Self::Short | Self::UShort => 2,
            Self::Int | Self::UInt | Self::Float => 4,
            Self::Double | Self::Int64 | Self::Complex => 8,
            Self::DComplex => 16,
        }
    }

    /// Width of the units that are byte swapped (complex values are two floats).
    fn swap_unit(self) -> usize {
        match self {
            Self::Complex => 4,
            Self::DComplex => 8,
            other => other.size(),
        }
    }

    /// Native bytes per value as returned to the caller (booleans as one byte).
    pub fn native_size(self) -> usize {
        if self == Self::Bool { 1 } else { self.size() }
    }
}

/// A column description from `table.dat`, with its data manager binding.
#[derive(Clone, Debug)]
pub struct ColumnDesc {
    pub name: String,
    pub dtype: DataType,
    pub is_array: bool,
    /// `ColumnDesc::Option` bits: 1 Direct, 2 Undefined, 4 FixedShape.
    pub option: i32,
    pub ndim: i32,
    /// Fixed cell shape in casacore (Fortran) axis order, empty if not fixed.
    pub shape: Vec<i64>,
    /// Every row has `shape`: the FixedShape option with a shape in the
    /// description, or a shape set for the whole column in its binding.
    pub fixed_shape: bool,
    pub max_length: u32,
    pub manager_type: String,
    pub manager_name: String,
    pub manager_seq: u32,
}

impl ColumnDesc {
    pub fn is_direct(&self) -> bool {
        self.option & 1 != 0
    }
}

/// One column read: native bytes of `nrows` cells of `shape` in Fortran
/// order, or `strings` for string columns.
#[derive(Clone, Debug, Default)]
pub struct ColumnData {
    pub dtype: Option<DataType>,
    pub shape: Vec<i64>,
    pub nrows: u64,
    pub bytes: Vec<u8>,
    pub strings: Vec<String>,
}

// ---------------------------------------------------------------------------
// AipsIO: the serialisation used by table.dat and the storage-manager headers.

/// An AipsIO object header as read: where it starts, its length (from the
/// length field to its end), type and version.
pub struct Object {
    pub start: usize,
    pub length: usize,
    pub kind: String,
    pub version: u32,
}

/// A reading position in AipsIO bytes (canonical big- or little-endian).
pub struct Cursor<'a> {
    pub bytes: &'a [u8],
    pub pos: usize,
    pub big: bool,
}

impl<'a> Cursor<'a> {
    pub fn new(bytes: &'a [u8], big: bool) -> Self {
        Cursor { bytes, pos: 0, big }
    }

    pub fn take(&mut self, n: usize) -> Result<&'a [u8]> {
        let out = self
            .bytes
            .get(self.pos..self.pos + n)
            .ok_or_else(|| MsError(format!("truncated AipsIO object at byte {}", self.pos)))?;
        self.pos += n;
        Ok(out)
    }

    pub fn u8(&mut self) -> Result<u8> {
        Ok(self.take(1)?[0])
    }

    pub fn bool(&mut self) -> Result<bool> {
        Ok(self.u8()? != 0)
    }

    pub fn u32(&mut self) -> Result<u32> {
        let b: [u8; 4] = self.take(4)?.try_into().unwrap();
        Ok(if self.big {
            u32::from_be_bytes(b)
        } else {
            u32::from_le_bytes(b)
        })
    }

    pub fn i32(&mut self) -> Result<i32> {
        Ok(self.u32()? as i32)
    }

    pub fn u64(&mut self) -> Result<u64> {
        let b: [u8; 8] = self.take(8)?.try_into().unwrap();
        Ok(if self.big {
            u64::from_be_bytes(b)
        } else {
            u64::from_le_bytes(b)
        })
    }

    pub fn i64(&mut self) -> Result<i64> {
        Ok(self.u64()? as i64)
    }

    pub fn string(&mut self) -> Result<String> {
        let n = self.u32()? as usize;
        Ok(String::from_utf8_lossy(self.take(n)?).into_owned())
    }

    pub fn magic(&mut self) -> Result<()> {
        if self.u32()? != MAGIC {
            return err("AipsIO magic value missing");
        }
        Ok(())
    }

    pub fn start(&mut self) -> Result<Object> {
        let start = self.pos;
        let length = self.u32()? as usize;
        let kind = self.string()?;
        let version = self.u32()?;
        Ok(Object {
            start,
            length,
            kind,
            version,
        })
    }

    pub fn start_expect(&mut self, kind: &str) -> Result<Object> {
        let object = self.start()?;
        if object.kind != kind {
            return err(format!(
                "expected AipsIO object {kind}, found {}",
                object.kind
            ));
        }
        Ok(object)
    }

    pub fn end(&mut self, object: &Object) {
        self.pos = object.start + object.length;
    }

    pub fn skip_object(&mut self) -> Result<()> {
        let object = self.start()?;
        self.end(&object);
        Ok(())
    }

    pub fn iposition(&mut self) -> Result<Vec<i64>> {
        let object = self.start_expect("IPosition")?;
        let n = self.u32()? as usize;
        let mut out = Vec::with_capacity(n);
        for _ in 0..n {
            out.push(match object.version {
                1 => i64::from(self.i32()?),
                2 => self.i64()?,
                v => return err(format!("IPosition version {v}")),
            });
        }
        self.end(&object);
        Ok(out)
    }

    pub fn block_u32(&mut self) -> Result<Vec<u32>> {
        let object = self.start_expect("Block")?;
        let n = self.u32()? as usize;
        let out = (0..n).map(|_| self.u32()).collect::<Result<Vec<_>>>()?;
        self.end(&object);
        Ok(out)
    }

    pub fn block_u64(&mut self) -> Result<Vec<u64>> {
        let object = self.start_expect("Block")?;
        let n = self.u32()? as usize;
        let out = (0..n).map(|_| self.u64()).collect::<Result<Vec<_>>>()?;
        self.end(&object);
        Ok(out)
    }
}

// ---------------------------------------------------------------------------
// Data files lent by the table writer (#491).

/// Read handles of a table's data files, by path, that the table writer
/// keeps open between its reads (`ms_write::TableWriter::read_column_slice`).
/// Opening a file this process has just written costs about 3 ms on Windows
/// (the real-time scan on open), and a writer that reads back many short
/// runs paid that on every read; a handle kept open sees every write made
/// since through the writer's own handle (the same file).
/// Only files written in place go through it: StandardStMan and
/// IncrementalStMan data files and tile files, never `table.dat` or a tiled
/// header (replaced by rename) nor an indirect array file (removed and made
/// anew). Every reader of these seeks before it reads (`read_at`,
/// `read_pieces`), so clones sharing a file position are safe.
#[derive(Default)]
pub struct OpenFiles(Vec<(PathBuf, File)>);

impl OpenFiles {
    /// Forget every handle.
    pub fn clear(&mut self) {
        self.0.clear();
    }

    pub fn len(&self) -> usize {
        self.0.len()
    }

    pub fn is_empty(&self) -> bool {
        self.0.is_empty()
    }
}

thread_local! {
    static OPEN_FILES: std::cell::RefCell<Option<OpenFiles>> =
        const { std::cell::RefCell::new(None) };
}

/// Run `f` with `files` lent to the reader on this thread: a data file it
/// opens is a clone of a kept handle, or opened and kept. `files` holds
/// every handle afterwards, also when `f` fails or panics.
pub fn with_open_files<R>(files: &mut OpenFiles, f: impl FnOnce() -> R) -> R {
    struct Back<'a>(&'a mut OpenFiles);
    impl Drop for Back<'_> {
        fn drop(&mut self) {
            if let Some(kept) = OPEN_FILES.with(|cell| cell.borrow_mut().take()) {
                *self.0 = kept;
            }
        }
    }
    let lent = std::mem::take(files);
    OPEN_FILES.with(|cell| *cell.borrow_mut() = Some(lent));
    let _back = Back(files);
    f()
}

/// Open a data file written in place (see `OpenFiles`) for reading.
fn open_data(path: &Path) -> std::io::Result<File> {
    OPEN_FILES.with(|cell| match cell.borrow_mut().as_mut() {
        None => File::open(path),
        Some(files) => {
            if let Some((_, f)) = files.0.iter().find(|(p, _)| p == path) {
                return f.try_clone();
            }
            let file = File::open(path)?;
            files.0.push((path.to_path_buf(), file.try_clone()?));
            Ok(file)
        }
    })
}

// ---------------------------------------------------------------------------
// Byte helpers for the data files.

/// Read `n` bytes at `offset` of `file`.
pub fn read_at(file: &mut File, offset: u64, n: usize) -> Result<Vec<u8>> {
    let mut out = Vec::new();
    read_at_into(file, offset, n, &mut out)?;
    Ok(out)
}

/// Read `n` bytes at `offset` of `file` into `buf`, replacing what it held
/// and reusing its allocation (issue #439): a buffer that already holds `n`
/// bytes, as a reused tile or bucket buffer does, is neither zero-filled nor
/// reallocated; only bytes beyond its old length are zeroed before the read.
/// A short read is an error, as in `read_at`; `buf`'s contents are then
/// unspecified.
pub fn read_at_into(file: &mut File, offset: u64, n: usize, buf: &mut Vec<u8>) -> Result<()> {
    // A size from a damaged header is not allocated for a file that ends
    // before it (#637). The seek comes first and the check does not look at
    // `buf`, so that the error does not depend on what `buf` held.
    file.seek(SeekFrom::Start(offset))?;
    if n > READ_GAP_BYTES {
        let length = file.metadata()?.len();
        if offset.checked_add(n as u64).is_none_or(|end| end > length) {
            return err(format!(
                "read of {n} bytes at {offset} failed: failed to fill whole buffer"
            ));
        }
    }
    buf.truncate(n);
    buf.resize(n, 0);
    file.read_exact(buf)
        .map_err(|e| MsError(format!("read of {n} bytes at {offset} failed: {e}")))?;
    Ok(())
}

fn read_u32(bytes: &[u8], at: usize, big: bool) -> Result<u32> {
    let b: [u8; 4] = bytes
        .get(at..at + 4)
        .ok_or_else(|| MsError("truncated bucket".into()))?
        .try_into()
        .unwrap();
    Ok(if big {
        u32::from_be_bytes(b)
    } else {
        u32::from_le_bytes(b)
    })
}

fn read_i32(bytes: &[u8], at: usize, big: bool) -> Result<i32> {
    Ok(read_u32(bytes, at, big)? as i32)
}

fn read_u64(bytes: &[u8], at: usize, big: bool) -> Result<u64> {
    let b: [u8; 8] = bytes
        .get(at..at + 8)
        .ok_or_else(|| MsError("truncated bucket".into()))?
        .try_into()
        .unwrap();
    Ok(if big {
        u64::from_be_bytes(b)
    } else {
        u64::from_le_bytes(b)
    })
}

/// Append `count` values of `dtype` from the file bytes, swapping to the
/// host order when the file is big-endian.
fn convert_into(
    out: &mut Vec<u8>,
    src: &[u8],
    dtype: DataType,
    count: usize,
    big: bool,
) -> Result<()> {
    let size = dtype.size();
    let bytes = src
        .get(..count * size)
        .ok_or_else(|| MsError("truncated value run".into()))?;
    if big == cfg!(target_endian = "big") || size <= 1 {
        out.extend_from_slice(bytes);
    } else {
        let unit = dtype.swap_unit();
        for chunk in bytes.chunks_exact(unit) {
            out.extend(chunk.iter().rev());
        }
    }
    Ok(())
}

/// Append `count` booleans stored as bits from bit `bit0` of `src`, least
/// significant bit first.
fn bits_into(out: &mut Vec<u8>, src: &[u8], bit0: usize, count: usize) -> Result<()> {
    if count == 0 {
        return Ok(());
    }
    if bit0 + count > src.len() * 8 {
        return err("truncated boolean bits");
    }
    let (first, last) = (bit0 / 8, (bit0 + count - 1) / 8);
    let skip = bit0 % 8;
    let mut expanded = Vec::with_capacity((last - first + 1) * 8);
    for &byte in &src[first..=last] {
        expanded.extend_from_slice(&[
            byte & 1,
            (byte >> 1) & 1,
            (byte >> 2) & 1,
            (byte >> 3) & 1,
            (byte >> 4) & 1,
            (byte >> 5) & 1,
            (byte >> 6) & 1,
            (byte >> 7) & 1,
        ]);
    }
    out.extend_from_slice(&expanded[skip..skip + count]);
    Ok(())
}

fn product(shape: &[i64]) -> usize {
    shape.iter().map(|&s| s.max(0) as usize).product()
}

// ---------------------------------------------------------------------------
// StandardStMan.

struct SsmIndex {
    last_row: Vec<u64>,
    bucket: Vec<u32>,
}

impl SsmIndex {
    /// The index entry and first row of the bucket holding `row`.
    fn find(&self, row: u64) -> Result<(usize, u64)> {
        let i = self.last_row.partition_point(|&last| last < row);
        if i >= self.last_row.len() {
            return err(format!("row {row} beyond the StandardStMan index"));
        }
        let first = if i == 0 { 0 } else { self.last_row[i - 1] + 1 };
        Ok((i, first))
    }
}

enum SsmKind {
    Scalar,
    FixedString(usize),
    IndirectString,
    Direct(usize),
    Indirect,
    /// A non-direct string array (casacore's SSMIndStringColumn): a 12-byte
    /// (bucket, offset, length) slot per row into the string buckets. A
    /// fixed-shape column (Some) stores the strings only; a variable-shape
    /// one (None) stores the shape and a filled flag first. Unlike numeric
    /// indirect arrays, nothing of it is in `table.fNi`.
    IndirectStringArray(Option<Vec<i64>>),
}

struct SsmColumn {
    dtype: DataType,
    kind: SsmKind,
    /// Bytes per row in the bucket (bits for booleans).
    external_bits: usize,
}

struct Ssm {
    data_file: PathBuf,
    big: bool,
    bucket_size: usize,
    nr_buckets: u32,
    col_offset: Vec<u32>,
    col_index: Vec<u32>,
    indices: Vec<SsmIndex>,
    columns: Vec<SsmColumn>,
}

impl Ssm {
    fn open(table: &TableFiles, seq: u32, blob: &[u8], columns: &[&ColumnDesc]) -> Result<Self> {
        let mut c = Cursor::new(blob, true);
        c.magic()?;
        let object = c.start_expect("SSM")?;
        let _name = c.string()?;
        let col_offset = c.block_u32()?;
        let col_index = c.block_u32()?;
        c.end(&object);
        let data_file = table.file(seq, "");
        let header = read_at(&mut open_path(&data_file)?, 0, BUCKET_START as usize)?;
        let mut h = Cursor::new(&header, !table.little);
        h.magic()?;
        let object = h.start_expect("StandardStMan")?;
        let big = if object.version >= 3 { h.bool()? } else { true };
        if big == table.little {
            return err("StandardStMan endian flag mismatches the table");
        }
        let bucket_size = h.u32()? as usize;
        let nr_buckets = h.u32()?;
        let _pers_cache = h.u32()?;
        let _free = h.u32()?;
        let _first_free = h.i32()?;
        let nr_idx_buckets = h.u32()?;
        let first_idx_bucket = h.i32()?;
        let idx_bucket_offset = if object.version >= 2 {
            h.u32()? as usize
        } else {
            0
        };
        let _last_string_bucket = h.i32()?;
        let index_length = h.u32()? as usize;
        let nr_indices = h.u32()? as usize;
        // The index lives in a chain of buckets; each starts with two copies
        // of its own number (canonical format).
        let mut file = open_path(&data_file)?;
        let mut index_bytes = Vec::with_capacity(index_length);
        let mut bucket = first_idx_bucket;
        let mut left = index_length;
        for _ in 0..nr_idx_buckets {
            if bucket < 0 {
                return err("StandardStMan index bucket chain ends early");
            }
            let bytes = read_at(
                &mut file,
                BUCKET_START + bucket as u64 * bucket_size as u64,
                bucket_size,
            )?;
            let next = read_i32(&bytes, 4, true)?;
            let take = if idx_bucket_offset > 0 {
                &bytes[idx_bucket_offset..idx_bucket_offset + left]
            } else if left < bucket_size - 8 {
                &bytes[8..8 + left]
            } else {
                &bytes[8..bucket_size]
            };
            index_bytes.extend_from_slice(take);
            left = left.saturating_sub(bucket_size - 8);
            bucket = next;
        }
        let mut ic = Cursor::new(&index_bytes, big);
        let mut indices = Vec::with_capacity(nr_indices);
        for _ in 0..nr_indices {
            ic.magic()?;
            let object = ic.start_expect("SSMIndex")?;
            let n_used = ic.u32()? as usize;
            let _rows_per_bucket = ic.u32()?;
            let _n_columns = ic.u32()?;
            ic.skip_object()?; // free-space map
            let mut last_row = if object.version == 1 {
                ic.block_u32()?
                    .into_iter()
                    .map(u64::from)
                    .collect::<Vec<_>>()
            } else {
                ic.block_u64()?
            };
            let mut bucket = ic.block_u32()?;
            last_row.truncate(n_used);
            bucket.truncate(n_used);
            indices.push(SsmIndex { last_row, bucket });
            ic.end(&object);
        }
        let mut cols = Vec::with_capacity(columns.len());
        for desc in columns {
            let (kind, external_bits) = match (desc.dtype, desc.is_array, desc.is_direct()) {
                (DataType::Str, false, _) if desc.max_length > 0 => (
                    SsmKind::FixedString(desc.max_length as usize),
                    8 * desc.max_length as usize,
                ),
                (DataType::Str, false, _) => (SsmKind::IndirectString, 8 * 12),
                (DataType::Bool, false, _) => (SsmKind::Scalar, 1),
                (dt, false, _) => (SsmKind::Scalar, 8 * dt.size()),
                (DataType::Str, true, true) => (SsmKind::Direct(product(&desc.shape)), 8 * 12),
                (DataType::Bool, true, true) => {
                    (SsmKind::Direct(product(&desc.shape)), product(&desc.shape))
                }
                (dt, true, true) => (
                    SsmKind::Direct(product(&desc.shape)),
                    8 * dt.size() * product(&desc.shape),
                ),
                (DataType::Str, true, false) => (
                    SsmKind::IndirectStringArray(desc.fixed_shape.then(|| desc.shape.clone())),
                    8 * 12,
                ),
                (_, true, false) => (SsmKind::Indirect, 64),
            };
            cols.push(SsmColumn {
                dtype: desc.dtype,
                kind,
                external_bits,
            });
        }
        // After a `removecols` casacore (3.8.1, read from its tables' bytes)
        // has moved the later columns' entries forward and left both blocks
        // at their old length, so they are longer than the manager's column
        // list; entry `i` is the `i`-th remaining column's (issue #514). The
        // tail is stale and is not read.
        if col_offset.len() < cols.len() || col_index.len() < cols.len() {
            return err("StandardStMan lists fewer columns than the table binds to it");
        }
        let mut col_offset = col_offset;
        let mut col_index = col_index;
        col_offset.truncate(cols.len());
        col_index.truncate(cols.len());
        Ok(Ssm {
            data_file,
            big,
            bucket_size,
            nr_buckets,
            col_offset,
            col_index,
            indices,
            columns: cols,
        })
    }

    /// Bucket `n` into `buf` (its allocation reused).
    fn bucket_into(&self, file: &mut File, n: u32, buf: &mut Vec<u8>) -> Result<()> {
        if n >= self.nr_buckets {
            return err(format!("StandardStMan bucket {n} beyond the file"));
        }
        read_at_into(
            file,
            BUCKET_START + u64::from(n) * self.bucket_size as u64,
            self.bucket_size,
            buf,
        )
    }

    /// The raw per-row slots of column `col` for each `(start, count)` run in
    /// `runs`, reusing one opened data file and up to 64 cached buckets, as
    /// `(bucket bytes, byte offset of the slot run, first slot in bucket,
    /// number of rows, first table row)` chunks.
    fn visit_runs(
        &self,
        file: &mut File,
        cache: &mut std::collections::HashMap<u32, Vec<u8>>,
        col: usize,
        runs: &[(u64, u64)],
        mut f: impl FnMut(&[u8], usize, usize, usize, u64) -> Result<()>,
    ) -> Result<()> {
        let index = &self.indices[self.col_index[col] as usize];
        let offset = self.col_offset[col] as usize;
        let bits = self.columns[col].external_bits;
        for &(start, count) in runs {
            let mut row = start;
            while row < start + count {
                let (entry, first) = index.find(row)?;
                let last = index.last_row[entry].min(start + count - 1);
                let bno = index.bucket[entry];
                if !cache.contains_key(&bno) {
                    if cache.len() >= 64 {
                        cache.clear();
                    }
                    let mut buf = Vec::new();
                    self.bucket_into(file, bno, &mut buf)?;
                    cache.insert(bno, buf);
                }
                let bytes = cache.get(&bno).unwrap();
                let in_bucket = (row - first) as usize;
                f(bytes, offset, in_bucket, (last - row + 1) as usize, row)
                    .map_err(|e| MsError(format!("{e} (bits per row {bits}, bucket {bno})")))?;
                row = last + 1;
            }
        }
        Ok(())
    }

    /// (row, record offset in the array file) of an indirect column's rows.
    fn array_offsets(
        &self,
        file: &mut File,
        cache: &mut std::collections::HashMap<u32, Vec<u8>>,
        col: usize,
        runs: &[(u64, u64)],
    ) -> Result<Vec<(u64, u64)>> {
        let big = self.big;
        let mut offsets = Vec::with_capacity(runs.iter().map(|r| r.1).sum::<u64>() as usize);
        self.visit_runs(file, cache, col, runs, |bucket, offset, first, n, row0| {
            for i in 0..n {
                offsets.push((
                    row0 + i as u64,
                    read_u64(bucket, offset + (first + i) * 8, big)?,
                ));
            }
            Ok(())
        })?;
        Ok(offsets)
    }

    fn read(&self, desc: &ColumnDesc, col: usize, start: u64, count: u64) -> Result<ColumnData> {
        self.read_runs(desc, col, &[(start, count)])
    }

    fn read_runs(&self, desc: &ColumnDesc, col: usize, runs: &[(u64, u64)]) -> Result<ColumnData> {
        let mut file = open_data(&self.data_file)?;
        let mut cache = std::collections::HashMap::new();
        let column = &self.columns[col];
        let big = self.big;
        let total: u64 = runs.iter().map(|&(_, c)| c).sum();
        let mut data = ColumnData {
            dtype: Some(column.dtype),
            nrows: total,
            ..Default::default()
        };
        match &column.kind {
            SsmKind::Scalar => {
                let dtype = column.dtype;
                data.bytes
                    .reserve_exact(total as usize * dtype.native_size());
                self.visit_runs(
                    &mut file,
                    &mut cache,
                    col,
                    runs,
                    |bucket, offset, first, n, _| {
                        if dtype == DataType::Bool {
                            bits_into(&mut data.bytes, &bucket[offset..], first, n)
                        } else {
                            convert_into(
                                &mut data.bytes,
                                &bucket[offset + first * dtype.size()..],
                                dtype,
                                n,
                                big,
                            )
                        }
                    },
                )?;
            }
            SsmKind::FixedString(len) => {
                let len = *len;
                data.strings.reserve(total as usize);
                self.visit_runs(
                    &mut file,
                    &mut cache,
                    col,
                    runs,
                    |bucket, offset, first, n, _| {
                        for i in 0..n {
                            let slot =
                                &bucket[offset + (first + i) * len..offset + (first + i + 1) * len];
                            let end = slot.iter().position(|&b| b == 0).unwrap_or(len);
                            data.strings
                                .push(String::from_utf8_lossy(&slot[..end]).into_owned());
                        }
                        Ok(())
                    },
                )?;
            }
            SsmKind::IndirectString => {
                let mut handler = StringBuckets::new(self)?;
                data.strings.reserve(total as usize);
                self.visit_runs(
                    &mut file,
                    &mut cache,
                    col,
                    runs,
                    |bucket, offset, first, n, _| {
                        for i in 0..n {
                            let at = offset + (first + i) * 12;
                            let (b, o, l) = (
                                read_i32(bucket, at, big)?,
                                read_i32(bucket, at + 4, big)?,
                                read_i32(bucket, at + 8, big)?,
                            );
                            let text = if l <= 8 {
                                bucket[at..at + l.max(0) as usize].to_vec()
                            } else {
                                handler.chars(b, o as usize, l as usize)?
                            };
                            data.strings
                                .push(String::from_utf8_lossy(&text).into_owned());
                        }
                        Ok(())
                    },
                )?;
            }
            SsmKind::Direct(nelem) => {
                let (nelem, dtype) = (*nelem, column.dtype);
                data.shape = desc.shape.clone();
                let mut handler = if dtype == DataType::Str {
                    data.strings.reserve(total as usize * nelem);
                    Some(StringBuckets::new(self)?)
                } else {
                    data.bytes
                        .reserve_exact(total as usize * nelem * dtype.native_size());
                    None
                };
                self.visit_runs(
                    &mut file,
                    &mut cache,
                    col,
                    runs,
                    |bucket, offset, first, n, _| match dtype {
                        DataType::Bool => {
                            bits_into(&mut data.bytes, &bucket[offset..], first * nelem, n * nelem)
                        }
                        DataType::Str => {
                            let h = handler.as_mut().unwrap();
                            for i in 0..n {
                                let at = offset + (first + i) * 12;
                                let (b, o, l) = (
                                    read_i32(bucket, at, big)?,
                                    read_i32(bucket, at + 4, big)?,
                                    read_i32(bucket, at + 8, big)?,
                                );
                                data.strings.extend(h.strings(b, o as usize, l, nelem)?);
                            }
                            Ok(())
                        }
                        dt => convert_into(
                            &mut data.bytes,
                            &bucket[offset + first * nelem * dt.size()..],
                            dt,
                            n * nelem,
                            big,
                        ),
                    },
                )?;
            }
            SsmKind::IndirectStringArray(fixed) => {
                let mut handler = StringBuckets::new(self)?;
                let mut have_shape = false;
                let name = &desc.name;
                self.visit_runs(
                    &mut file,
                    &mut cache,
                    col,
                    runs,
                    |bucket, offset, first, n, row0| {
                        for i in 0..n {
                            let row = row0 + i as u64;
                            let at = offset + (first + i) * 12;
                            let (b, o, l) = (
                                read_i32(bucket, at, big)?,
                                read_i32(bucket, at + 4, big)?,
                                read_i32(bucket, at + 8, big)?,
                            );
                            // As SSMStringHandler::get: an empty slot is an
                            // undefined cell (variable shape) or empty strings.
                            let (shape, filled) = match (fixed, l > 0) {
                                (Some(shape), true) => {
                                    handler.seek(b, o as usize)?;
                                    (shape.clone(), true)
                                }
                                (Some(shape), false) => (shape.clone(), false),
                                (None, true) => {
                                    let shape = handler.shape(b, o as usize)?;
                                    (shape, handler.int()? != 0)
                                }
                                (None, false) => {
                                    return err(format!("row {row} of {name} has no array"));
                                }
                            };
                            let nelem = product(&shape);
                            let head = if fixed.is_some() {
                                0
                            } else {
                                4 * (shape.len() + 2)
                            };
                            if filled && head + 4 * nelem > l as usize {
                                return err(format!(
                                    "row {row} of {name}: {nelem} strings do not fit in {l} bytes"
                                ));
                            }
                            if !have_shape {
                                data.shape = shape.clone();
                                have_shape = true;
                            } else if shape != data.shape {
                                return err(format!(
                                    "rows of {name} differ in shape; read fewer rows at once"
                                ));
                            }
                            if filled {
                                data.strings.extend(handler.next_strings(nelem)?);
                            } else {
                                data.strings
                                    .extend(std::iter::repeat_n(String::new(), nelem));
                            }
                        }
                        Ok(())
                    },
                )?;
            }
            SsmKind::Indirect => {
                let offsets = self.array_offsets(&mut file, &mut cache, col, runs)?;
                let mut ind = IndirectFile::open(&self.data_file, big)?;
                let mut have_shape = false;
                for &(row, offset) in &offsets {
                    if offset == 0 {
                        return err(format!("row {row} of {} has no array", desc.name));
                    }
                    let shape = ind.shape(offset)?;
                    if !desc.fixed_shape && desc.ndim > 0 && ind.version == 0 && shape.is_empty() {
                        return err(format!("row {row} of {} has no array", desc.name));
                    }
                    if !have_shape {
                        data.shape = shape.clone();
                        have_shape = true;
                    } else if shape != data.shape {
                        return err(format!(
                            "rows of {} differ in shape; read fewer rows at once",
                            desc.name
                        ));
                    }
                    ind.values(column.dtype, &shape, &mut data)?;
                }
            }
        }
        Ok(data)
    }
}

/// The string buckets of a StandardStMan file: 16 bytes of canonical
/// (big-endian) bookkeeping (a copy of the bucket number, the used length,
/// the deleted count, the next bucket), then characters. A string that does
/// not fit continues in the next bucket of the chain.
struct StringBuckets<'a> {
    ssm: &'a Ssm,
    file: File,
    current: i32,
    bytes: Vec<u8>,
    offset: usize,
}

impl<'a> StringBuckets<'a> {
    fn new(ssm: &'a Ssm) -> Result<Self> {
        Ok(StringBuckets {
            ssm,
            file: File::open(&ssm.data_file)?,
            current: -1,
            bytes: Vec::new(),
            offset: 0,
        })
    }

    fn seek(&mut self, bucket: i32, offset: usize) -> Result<()> {
        if bucket != self.current {
            if bucket < 0 {
                return err("string bucket chain ends early");
            }
            // A failed read leaves no bucket current.
            self.current = -1;
            self.ssm
                .bucket_into(&mut self.file, bucket as u32, &mut self.bytes)?;
            self.current = bucket;
        }
        self.offset = offset;
        Ok(())
    }

    /// The next `length` characters, following the chain as casacore does.
    fn read(&mut self, length: usize) -> Result<Vec<u8>> {
        let mut out = Vec::with_capacity(length);
        let mut guard = 0;
        while out.len() < length {
            let used = read_i32(&self.bytes, 4, true)?.max(0) as usize;
            let take = (length - out.len()).min(used.saturating_sub(self.offset));
            let at = 16 + self.offset;
            out.extend_from_slice(
                self.bytes
                    .get(at..at + take)
                    .ok_or_else(|| MsError("string bucket overrun".into()))?,
            );
            self.offset += take;
            if out.len() < length {
                let next = read_i32(&self.bytes, 12, true)?;
                guard += 1;
                if guard > self.ssm.nr_buckets {
                    return err("string bucket chain loops");
                }
                self.seek(next, 0)?;
            }
        }
        Ok(out)
    }

    /// `length` characters at (`bucket`, `offset`): one variable-length string.
    fn chars(&mut self, bucket: i32, offset: usize, length: usize) -> Result<Vec<u8>> {
        self.seek(bucket, offset)?;
        self.read(length)
    }

    /// `nelem` strings of a direct array at (`bucket`, `offset`): each a
    /// canonical int length and its characters; an unset array is empty.
    fn strings(
        &mut self,
        bucket: i32,
        offset: usize,
        length: i32,
        nelem: usize,
    ) -> Result<Vec<String>> {
        if length <= 0 {
            return Ok(vec![String::new(); nelem]);
        }
        self.seek(bucket, offset)?;
        self.next_strings(nelem)
    }

    /// One canonical (big-endian) int at the read position.
    fn int(&mut self) -> Result<i32> {
        let bytes = self.read(4)?;
        Ok(i32::from_be_bytes(bytes.try_into().unwrap()))
    }

    /// The shape at (`bucket`, `offset`) of a variable-shape string array: a
    /// canonical int dimension count, then the dimensions (Fortran order).
    fn shape(&mut self, bucket: i32, offset: usize) -> Result<Vec<i64>> {
        self.seek(bucket, offset)?;
        let ndim = self.int()?;
        if !(0..=64).contains(&ndim) {
            return err(format!("string array has {ndim} dimensions"));
        }
        (0..ndim)
            .map(|_| match self.int()? {
                d if d >= 0 => Ok(i64::from(d)),
                d => err(format!("string array has dimension {d}")),
            })
            .collect()
    }

    /// `nelem` strings at the read position, each a canonical int length
    /// and its characters.
    fn next_strings(&mut self, nelem: usize) -> Result<Vec<String>> {
        let mut out = Vec::with_capacity(nelem);
        for _ in 0..nelem {
            let len = self.int()?.max(0) as usize;
            let text = self.read(len)?;
            out.push(String::from_utf8_lossy(&text).into_owned());
        }
        Ok(out)
    }
}

/// The `table.fNi` file of indirect arrays (StManArrayFile).
struct IndirectFile {
    file: File,
    path: PathBuf,
    big: bool,
    version: u32,
    /// Byte offset of the values of the last `shape` call.
    data_at: u64,
}

impl IndirectFile {
    fn open(data_file: &Path, big: bool) -> Result<Self> {
        let mut name = data_file.as_os_str().to_owned();
        name.push("i");
        let path = PathBuf::from(name);
        let mut file =
            File::open(&path).map_err(|e| MsError(format!("{}: {e}", path.display())))?;
        let head =
            read_at(&mut file, 0, 4).map_err(|e| MsError(format!("{}: {e}", path.display())))?;
        let version = read_u32(&head, 0, big)?;
        Ok(IndirectFile {
            file,
            path,
            big,
            version,
            data_at: 0,
        })
    }

    /// Rank and the start of the dimensions. Only version 1 has a
    /// reference count before the rank. A v0 record can be just four bytes.
    fn rank(&mut self, offset: u64) -> Result<(usize, u64)> {
        let size = if self.version == 0 { 4 } else { 8 };
        let head = read_at(&mut self.file, offset, size)
            .map_err(|e| MsError(format!("{}: {e}", self.path.display())))?;
        Ok((
            read_u32(&head, size - 4, self.big)? as usize,
            offset + size as u64,
        ))
    }

    fn shape(&mut self, offset: u64) -> Result<Vec<i64>> {
        let (ndim, at) = self.rank(offset)?;
        let dims = read_at(&mut self.file, at, 4 * ndim)
            .map_err(|e| MsError(format!("{}: {e}", self.path.display())))?;
        let shape = (0..ndim)
            .map(|i| read_i32(&dims, 4 * i, self.big).map(i64::from))
            .collect::<Result<Vec<_>>>()?;
        self.data_at = at + (4 * ndim) as u64;
        Ok(shape)
    }

    fn values(&mut self, dtype: DataType, shape: &[i64], data: &mut ColumnData) -> Result<()> {
        let n = product(shape);
        match dtype {
            DataType::Bool => {
                let bytes = read_at(&mut self.file, self.data_at, n.div_ceil(8))?;
                bits_into(&mut data.bytes, &bytes, 0, n)
            }
            DataType::Str => {
                let offsets = read_at(&mut self.file, self.data_at, 4 * n)?;
                for i in 0..n {
                    let at = u64::from(read_u32(&offsets, 4 * i, self.big)?);
                    if at == 0 {
                        data.strings.push(String::new());
                        continue;
                    }
                    let len = read_u32(&read_at(&mut self.file, at, 4)?, 0, self.big)? as usize;
                    let text = read_at(&mut self.file, at + 4, len)?;
                    data.strings
                        .push(String::from_utf8_lossy(&text).into_owned());
                }
                Ok(())
            }
            dt => {
                // Read straight into the output; swap in place if needed.
                let at = data.bytes.len();
                data.bytes.resize(at + n * dt.size(), 0);
                self.file.seek(SeekFrom::Start(self.data_at))?;
                self.file.read_exact(&mut data.bytes[at..]).map_err(|e| {
                    MsError(format!(
                        "{}: indirect array read at {} failed: {e}",
                        self.path.display(),
                        self.data_at
                    ))
                })?;
                if self.big != cfg!(target_endian = "big") && dt.size() > 1 {
                    for unit in data.bytes[at..].chunks_exact_mut(dt.swap_unit()) {
                        unit.reverse();
                    }
                }
                Ok(())
            }
        }
    }
}

/// For a variable-shape StandardStMan array with a declared positive rank.
/// Native unwritten slots have offset zero. casacure 3.8.35 addcols instead
/// writes a v0 record with ndim=0 and no dimensions or payload (#645, W4).
/// Treat that complete record as unshaped. A short rank is an I/O error,
/// and even a zero-length axis or a singleton has a positive rank.
pub(crate) fn ssm_has_shape(data_file: &Path, big: bool, offset: u64) -> Result<bool> {
    if offset == 0 {
        return Ok(false);
    }
    let mut ind = IndirectFile::open(data_file, big)?;
    Ok(ind.version != 0 || ind.rank(offset)?.0 != 0)
}

// ---------------------------------------------------------------------------
// IncrementalStMan: scalars, Direct arrays (values in the bucket) and
// indirect arrays (`ISMIndColumn`: an 8-byte offset in the bucket into the
// `table.fNi` array file, 0 for a row without an array), each column form
// as `ism.rs` writes it (research/msv2-edge-cases.md, R1 and R2).

/// How one column's values sit in an IncrementalStMan bucket.
#[derive(Clone, Debug, PartialEq)]
enum IsmValue {
    /// A numeric or Bool scalar (n 1) or a Direct array of n values; Bool
    /// as bits from bit 0.
    Values(DataType, usize),
    /// A string scalar (n 1) or a Direct string array of n strings
    /// (`ISMColumn::fromString`).
    Strings(usize),
    /// An indirect array, string arrays included.
    Indirect(DataType),
    /// Refused for this column only; the manager's other columns read.
    Unsupported(String),
}

struct Ism {
    data_file: PathBuf,
    big: bool,
    bucket_size: usize,
    /// Start rows of the buckets, with the total row count last.
    rows: Vec<u64>,
    buckets: Vec<u32>,
    columns: Vec<IsmValue>,
}

impl Ism {
    fn open(table: &TableFiles, seq: u32, blob: &[u8], columns: &[&ColumnDesc]) -> Result<Self> {
        let mut c = Cursor::new(blob, true);
        c.magic()?;
        let object = c.start_expect("ISM")?;
        let _name = c.string()?;
        c.end(&object);
        let data_file = table.file(seq, "");
        let mut file = open_path(&data_file)?;
        let header = read_at(&mut file, 0, BUCKET_START as usize)?;
        let mut h = Cursor::new(&header, !table.little);
        h.magic()?;
        let object = h.start_expect("IncrementalStMan")?;
        let big = if object.version >= 5 { h.bool()? } else { true };
        if big == table.little {
            return err("IncrementalStMan endian flag mismatches the table");
        }
        let bucket_size = h.u32()? as usize;
        let nbucket_init = h.u32()?;
        // The index object follows the initial buckets, as a top-level object.
        let index_at = BUCKET_START + u64::from(nbucket_init) * bucket_size as u64;
        let size = file.metadata()?.len();
        let index_bytes = read_at(&mut file, index_at, (size - index_at) as usize)?;
        let mut ic = Cursor::new(&index_bytes, big);
        ic.magic()?;
        let object = ic.start_expect("ISMIndex")?;
        let n_used = ic.u32()? as usize;
        let mut rows = if object.version > 1 {
            ic.block_u64()?
        } else {
            ic.block_u32()?.into_iter().map(u64::from).collect()
        };
        let mut buckets = ic.block_u32()?;
        rows.truncate(n_used + 1);
        buckets.truncate(n_used);
        let cols = columns.iter().map(|&desc| Self::form(desc)).collect();
        Ok(Ism {
            data_file,
            big,
            bucket_size,
            rows,
            buckets,
            columns: cols,
        })
    }

    /// The bucket form of a column, as `ism.rs`'s `ism_col`: arrays without
    /// the Direct option bit are indirect.
    fn form(desc: &ColumnDesc) -> IsmValue {
        if !desc.is_array {
            return match desc.dtype {
                DataType::Str => IsmValue::Strings(1),
                dt => IsmValue::Values(dt, 1),
            };
        }
        if desc.option & 1 == 0 {
            return IsmValue::Indirect(desc.dtype);
        }
        if !desc.fixed_shape || desc.shape.is_empty() {
            return IsmValue::Unsupported(format!(
                "IncrementalStMan Direct array column {} without a fixed shape is not supported",
                desc.name
            ));
        }
        match desc.dtype {
            DataType::Str => IsmValue::Strings(product(&desc.shape)),
            dt => IsmValue::Values(dt, product(&desc.shape)),
        }
    }

    /// Whether column `col` reads (false: refused on its own).
    fn supports(&self, col: usize) -> bool {
        !matches!(self.columns[col], IsmValue::Unsupported(_))
    }

    fn read(&self, desc: &ColumnDesc, col: usize, start: u64, count: u64) -> Result<ColumnData> {
        self.read_runs(desc, col, &[(start, count)])
    }

    fn read_runs(&self, desc: &ColumnDesc, col: usize, runs: &[(u64, u64)]) -> Result<ColumnData> {
        let form = &self.columns[col];
        if let IsmValue::Unsupported(reason) = form {
            return err(reason.clone());
        }
        let mut file = open_data(&self.data_file)?;
        let total: u64 = runs.iter().map(|&(_, c)| c).sum();
        let mut data = ColumnData {
            dtype: Some(desc.dtype),
            nrows: total,
            ..Default::default()
        };
        if let IsmValue::Values(dt, nelem) = form {
            data.bytes
                .reserve_exact(total as usize * nelem * dt.native_size());
        }
        if desc.is_array && !matches!(form, IsmValue::Indirect(_)) {
            data.shape = desc.shape.clone();
        }
        // The array file of the indirect columns, opened at their first read.
        let mut ind: Option<IndirectFile> = None;
        let mut have_shape = false;
        #[allow(clippy::type_complexity)]
        let mut cache: std::collections::HashMap<usize, (Vec<u8>, Vec<(u64, u32)>)> =
            std::collections::HashMap::new();
        for &(start, count) in runs {
            let mut row = start;
            while row < start + count {
                let i = self.rows.partition_point(|&r| r <= row).saturating_sub(1);
                if i + 1 >= self.rows.len() {
                    return err(format!("row {row} beyond the IncrementalStMan index"));
                }
                let (bucket_start, bucket_end) = (self.rows[i], self.rows[i + 1]);
                if !cache.contains_key(&i) {
                    if cache.len() >= 64 {
                        cache.clear();
                    }
                    let mut bytes = Vec::new();
                    read_at_into(
                        &mut file,
                        BUCKET_START + u64::from(self.buckets[i]) * self.bucket_size as u64,
                        self.bucket_size,
                        &mut bytes,
                    )?;
                    let intervals = self.intervals(&bytes, col)?;
                    cache.insert(i, (bytes, intervals));
                }
                let (bytes, intervals) = cache.get(&i).unwrap();
                let last = (bucket_end - 1).min(start + count - 1);
                while row <= last {
                    let local = row - bucket_start;
                    let k = intervals
                        .partition_point(|&(r, _)| r <= local)
                        .saturating_sub(1);
                    let (_, offset) = intervals[k];
                    let until = intervals
                        .get(k + 1)
                        .map_or(bucket_end - bucket_start, |&(r, _)| r);
                    let n = (until.min(last - bucket_start + 1) - local) as usize;
                    let value_at = 4 + offset as usize;
                    match form {
                        IsmValue::Values(DataType::Bool, 1) => {
                            let bit = (bytes.get(value_at).copied().unwrap_or(0)) & 1;
                            data.bytes.extend(std::iter::repeat_n(bit, n));
                        }
                        IsmValue::Values(DataType::Bool, nelem) => {
                            let mut one = Vec::with_capacity(*nelem);
                            let src = bytes.get(value_at..).unwrap_or(&[]);
                            bits_into(&mut one, src, 0, *nelem)?;
                            for _ in 0..n {
                                data.bytes.extend_from_slice(&one);
                            }
                        }
                        IsmValue::Values(dt, nelem) => {
                            let mut one = Vec::with_capacity(dt.size() * nelem);
                            let src = bytes.get(value_at..).unwrap_or(&[]);
                            convert_into(&mut one, src, *dt, *nelem, self.big)?;
                            for _ in 0..n {
                                data.bytes.extend_from_slice(&one);
                            }
                        }
                        IsmValue::Strings(nelem) => {
                            let src = bytes.get(value_at..).unwrap_or(&[]);
                            let one = ism_strings(src, *nelem, self.big)?;
                            for _ in 0..n {
                                data.strings.extend(one.iter().cloned());
                            }
                        }
                        IsmValue::Indirect(dt) => {
                            let at = read_u64(bytes, value_at, self.big)?;
                            if at == 0 {
                                return err(format!("row {row} of {} has no array", desc.name));
                            }
                            if ind.is_none() {
                                ind = Some(IndirectFile::open(&self.data_file, self.big)?);
                            }
                            let array = ind.as_mut().unwrap();
                            let shape = array.shape(at)?;
                            if !have_shape {
                                data.shape = shape.clone();
                                have_shape = true;
                            } else if shape != data.shape {
                                return err(format!(
                                    "rows of {} differ in shape; read fewer rows at once",
                                    desc.name
                                ));
                            }
                            let mut one = ColumnData::default();
                            array.values(*dt, &shape, &mut one)?;
                            for _ in 0..n {
                                data.bytes.extend_from_slice(&one.bytes);
                                data.strings.extend(one.strings.iter().cloned());
                            }
                        }
                        IsmValue::Unsupported(_) => unreachable!("refused above"),
                    }
                    row += n as u64;
                }
            }
        }
        Ok(data)
    }

    /// (first row, record offset in the array file) of each interval of an
    /// indirect column within rows `start..start+count`.
    fn array_offsets(&self, col: usize, start: u64, count: u64) -> Result<Vec<(u64, u64)>> {
        let mut file = open_data(&self.data_file)?;
        let (mut row, end) = (start, start + count);
        let mut offsets = Vec::new();
        while row < end {
            let i = self.rows.partition_point(|&r| r <= row).saturating_sub(1);
            if i + 1 >= self.rows.len() {
                return err(format!("row {row} beyond the IncrementalStMan index"));
            }
            let at = BUCKET_START + u64::from(self.buckets[i]) * self.bucket_size as u64;
            let bytes = read_at(&mut file, at, self.bucket_size)?;
            let intervals = self.intervals(&bytes, col)?;
            for (k, &(first, value)) in intervals.iter().enumerate() {
                let from = (self.rows[i] + first).max(row);
                let to = intervals
                    .get(k + 1)
                    .map_or(self.rows[i + 1], |&(r, _)| self.rows[i] + r);
                if from < to.min(end) {
                    offsets.push((from, read_u64(&bytes, 4 + value as usize, self.big)?));
                }
            }
            row = self.rows[i + 1];
        }
        Ok(offsets)
    }

    /// (first local row, data offset) of the value intervals of `col` in a bucket.
    fn intervals(&self, bytes: &[u8], col: usize) -> Result<Vec<(u64, u32)>> {
        let big = self.big;
        let word = read_u32(bytes, 0, big)?;
        let wide = word & 0xf000_0000 != 0;
        let mut at = (word & 0x0fff_ffff) as usize;
        let mut out = Vec::new();
        for c in 0..self.columns.len() {
            let n = read_u32(bytes, at, big)? as usize;
            at += 4;
            let mut rows = Vec::with_capacity(n);
            for _ in 0..n {
                rows.push(if wide {
                    let r = read_u64(bytes, at, big)?;
                    at += 8;
                    r
                } else {
                    let r = u64::from(read_u32(bytes, at, big)?);
                    at += 4;
                    r
                });
            }
            let mut offsets = Vec::with_capacity(n);
            for _ in 0..n {
                offsets.push(read_u32(bytes, at, big)?);
                at += 4;
            }
            if c == col {
                out = rows.into_iter().zip(offsets).collect();
                break;
            }
        }
        if out.is_empty() {
            return err("IncrementalStMan bucket without values for the column");
        }
        Ok(out)
    }
}

/// `n` strings of an IncrementalStMan value (`ISMColumn::toString`): the
/// total length (itself included), then the characters of one string, or
/// for several strings each one's length and characters.
fn ism_strings(src: &[u8], n: usize, big: bool) -> Result<Vec<String>> {
    let total = read_u32(src, 0, big)? as usize;
    let body = src
        .get(4..total.max(4))
        .ok_or_else(|| MsError("truncated IncrementalStMan string".into()))?;
    if n == 1 {
        return Ok(vec![String::from_utf8_lossy(body).into_owned()]);
    }
    let mut out = Vec::with_capacity(n);
    let mut at = 0;
    for _ in 0..n {
        let len = read_u32(body, at, big)? as usize;
        let text = body
            .get(at + 4..at + 4 + len)
            .ok_or_else(|| MsError("truncated IncrementalStMan string".into()))?;
        out.push(String::from_utf8_lossy(text).into_owned());
        at += 4 + len;
    }
    Ok(out)
}

// ---------------------------------------------------------------------------
// TiledShapeStMan, TiledColumnStMan and TiledCellStMan.

struct Cube {
    shape: Vec<i64>,
    tile: Vec<i64>,
    tiles_per_dim: Vec<i64>,
    file: Option<usize>,
    file_offset: u64,
    bucket_size: usize,
    tile_pixels: usize,
}

struct Tsm {
    big: bool,
    files: Vec<Option<PathBuf>>,
    cubes: Vec<Cube>,
    /// Per data column (in table order): its byte offset in a tile.
    column_offset: Vec<usize>,
    columns: Vec<DataType>,
    nrdim: usize,
    row_map: Vec<u32>,
    cube_map: Vec<u32>,
    pos_map: Vec<u32>,
    by_row: bool,
    /// TiledCellStMan: hypercube `row` holds row `row`'s cell, given a
    /// trailing axis of length 1 here so that it reads as a one-row cube.
    cube_per_row: bool,
}

impl Tsm {
    fn open(table: &TableFiles, seq: u32, kind: &str, columns: &[&ColumnDesc]) -> Result<Self> {
        let header_file = table.file(seq, "");
        let header = read_path(&header_file)?;
        let mut h = Cursor::new(&header, true);
        h.magic()?;
        let outer = h.start_expect(kind)?;
        let fixed_tile = if kind == "TiledColumnStMan" || kind == "TiledCellStMan" {
            Some(h.iposition()?)
        } else {
            None
        };
        let inner = h.start_expect("TiledStMan")?;
        let big = if inner.version >= 2 { h.bool()? } else { true };
        if big == table.little {
            return err("TiledStMan endian flag mismatches the table");
        }
        let seqnr = h.u32()?;
        let nrrow = if inner.version >= 3 {
            h.u64()?
        } else {
            u64::from(h.u32()?)
        };
        let ncol = h.u32()? as usize;
        if seqnr != seq || ncol != columns.len() || nrrow != table.nrows {
            return err(format!(
                "TiledStMan header of {} mismatches the table",
                header_file.display()
            ));
        }
        let mut dtypes = Vec::with_capacity(ncol);
        for desc in columns {
            let code = h.i32()?;
            if code != desc.dtype.code() {
                return err("TiledStMan header data type mismatches the column");
            }
            dtypes.push(desc.dtype);
        }
        let _hypercolumn = h.string()?;
        let _max_cache = if inner.version >= 3 {
            h.u64()?
        } else {
            u64::from(h.u32()?)
        };
        let cube_per_row = kind == "TiledCellStMan";
        // A TiledCellStMan's hypercubes are cells (no row axis): read them
        // with a trailing row axis of length 1.
        let nrdim = h.u32()? as usize + usize::from(cube_per_row);
        let nfile = if inner.version >= 3 {
            h.u64()?
        } else {
            u64::from(h.u32()?)
        } as usize;
        let mut files = Vec::with_capacity(nfile);
        for _ in 0..nfile {
            if h.bool()? {
                let version = h.u32()?;
                let file_seq = h.u32()?;
                let _length = if version == 1 {
                    u64::from(h.u32()?)
                } else {
                    h.u64()?
                };
                files.push(Some(table.file(seq, &format!("_TSM{file_seq}"))));
            } else {
                files.push(None);
            }
        }
        // Data columns share a tile in descending order of pixel size
        // (stable), each column's values contiguous.
        let pixel = |dt: DataType| dt.size();
        let mut order: Vec<usize> = (0..ncol).collect();
        order.sort_by(|&a, &b| pixel(dtypes[b]).cmp(&pixel(dtypes[a])));
        let ncube = if inner.version >= 3 {
            h.u64()?
        } else {
            u64::from(h.u32()?)
        } as usize;
        let mut cubes = Vec::with_capacity(ncube);
        for _ in 0..ncube {
            let version = h.u32()?;
            h.skip_object()?; // id/coordinate values record
            let _extensible = h.bool()?;
            let _nrdim = h.u32()?;
            let mut shape = h.iposition()?;
            let mut tile = h.iposition()?;
            if cube_per_row && !shape.is_empty() {
                shape.push(1);
                tile.push(1);
            }
            let file_seq = h.i32()?;
            let file_offset = if version == 1 {
                u64::from(h.u32()?)
            } else {
                h.u64()?
            };
            let tiles_per_dim: Vec<i64> = shape
                .iter()
                .zip(&tile)
                .map(|(&s, &t)| if t > 0 { (s + t - 1) / t } else { 0 })
                .collect();
            let tile_pixels = product(&tile);
            let bucket_size: usize = dtypes.iter().map(|&dt| tile_bytes(dt, tile_pixels)).sum();
            cubes.push(Cube {
                shape,
                tile,
                tiles_per_dim,
                file: (file_seq >= 0).then_some(file_seq as usize),
                file_offset,
                bucket_size,
                tile_pixels,
            });
        }
        h.end(&inner);
        let (mut row_map, mut cube_map, mut pos_map) = (Vec::new(), Vec::new(), Vec::new());
        let by_row = fixed_tile.is_none() && !cube_per_row;
        if by_row {
            let _default_tile = h.iposition()?;
            let n = h.u32()? as usize;
            row_map = h.block_u32()?;
            cube_map = h.block_u32()?;
            pos_map = h.block_u32()?;
            row_map.truncate(n);
            cube_map.truncate(n);
            pos_map.truncate(n);
        }
        h.end(&outer);
        // Byte offsets of the columns within a tile depend on the tile size,
        // which may differ per cube; store the order and compute per read.
        let mut column_offset = vec![0usize; ncol];
        for (rank, &c) in order.iter().enumerate() {
            column_offset[c] = rank;
        }
        Ok(Tsm {
            big,
            files,
            cubes,
            column_offset,
            columns: dtypes,
            nrdim,
            row_map,
            cube_map,
            pos_map,
            by_row,
            cube_per_row,
        })
    }

    /// Byte offset of column `col` in a tile of `cube`.
    fn offset_in_tile(&self, col: usize, cube: &Cube) -> usize {
        let rank = self.column_offset[col];
        let mut sizes: Vec<(usize, usize)> = (0..self.columns.len())
            .map(|c| {
                (
                    self.column_offset[c],
                    tile_bytes(self.columns[c], cube.tile_pixels),
                )
            })
            .collect();
        sizes.sort();
        sizes.iter().take(rank).map(|&(_, bytes)| bytes).sum()
    }

    /// Hypercube index and position along the last axis, if assigned.
    fn cell_location(&self, row: u64) -> Option<(usize, i64)> {
        if self.cube_per_row {
            // A row whose cell was never given a shape has an empty cube.
            return match self.cubes.get(row as usize) {
                Some(cube) if !cube.shape.is_empty() => Some((row as usize, 0)),
                _ => None,
            };
        }
        if !self.by_row {
            return Some((0, row as i64));
        }
        if self.row_map.is_empty() || row > u64::from(*self.row_map.last().unwrap()) {
            return None;
        }
        let i = self.row_map.partition_point(|&r| u64::from(r) < row);
        let cube = self.cube_map[i] as usize;
        if cube == 0 {
            return None;
        }
        Some((
            cube,
            i64::from(self.pos_map[i]) - (i64::from(self.row_map[i]) - row as i64),
        ))
    }

    fn locate(&self, row: u64) -> Result<(usize, i64)> {
        self.cell_location(row)
            .ok_or_else(|| MsError(format!("row {row} has no tiled array")))
    }

    /// Rows `rows` (`count` of them, in any order) of a column, each cell
    /// cut to `slice` (per cell axis, casacore order: first pixel and
    /// length; None the whole cell). Only the tiles that intersect the
    /// slice are read, through one tile cache for every row.
    fn read<I: Iterator<Item = u64>>(
        &self,
        desc: &ColumnDesc,
        col: usize,
        rows: I,
        count: u64,
        slice: Option<&[(i64, i64)]>,
    ) -> Result<ColumnData> {
        if self.nrdim < 2 {
            return err(format!(
                "tiled scalar column {} is not supported",
                desc.name
            ));
        }
        // Rows in ascending order (ranges, and the stages' row lists) go
        // straight from the file into the output (#439; booleans unpacked
        // from the span read, #461); rows in any other order take the tile
        // cache below.
        let rows: Vec<u64> = rows.collect();
        if rows.windows(2).all(|w| w[0] < w[1]) {
            return self.read_ascending(desc, col, &rows, slice);
        }
        self.read_cached(desc, col, rows.into_iter(), count, slice)
    }

    /// `read` through a cache of whole tiles: any row order, any type.
    fn read_cached<I: Iterator<Item = u64>>(
        &self,
        desc: &ColumnDesc,
        col: usize,
        rows: I,
        count: u64,
        slice: Option<&[(i64, i64)]>,
    ) -> Result<ColumnData> {
        let dtype = self.columns[col];
        let mut data = ColumnData {
            dtype: Some(dtype),
            nrows: count,
            ..Default::default()
        };
        let mut cache: HashMap<(usize, usize), Vec<u8>> = HashMap::new();
        // The buffers of evicted tiles, read into again: once the cache has
        // filled, a tile is neither allocated nor zero-filled (#439).
        let mut spare: Vec<Vec<u8>> = Vec::new();
        let mut capacity = TILE_CACHE;
        let mut handles: HashMap<usize, File> = HashMap::new();
        let last = self.nrdim - 1;
        let native = dtype.native_size();
        let mut first_cell: Option<Vec<i64>> = None;
        let mut lo: Vec<i64> = Vec::new();
        // Bytes of one output cell, and the rows written so far.
        let mut cell_bytes = 0usize;
        let mut done = 0usize;
        // What depends on the hypercube only, kept while consecutive rows
        // share it: strides of the tile grid, of the pixels inside a tile
        // and of the output cell (the slice's lengths), the column's offset
        // in a tile, the tiles the region intersects per axis, and whether
        // a cell is one contiguous run of one tile.
        let mut geometry_of: Option<usize> = None;
        let mut grid_stride = vec![1i64; self.nrdim];
        let mut pixel_stride = vec![1i64; self.nrdim];
        let mut out_stride = vec![1i64; last];
        let mut column_at = 0usize;
        let mut t_lo: Vec<i64> = Vec::with_capacity(last);
        let mut t_hi: Vec<i64> = Vec::with_capacity(last);
        let mut contiguous = false;
        // Per-tile scratch, reused.
        let mut tpos: Vec<i64> = Vec::with_capacity(last);
        let mut b_start: Vec<i64> = Vec::with_capacity(last);
        let mut b_len: Vec<i64> = Vec::with_capacity(last);
        let mut idx: Vec<i64> = Vec::with_capacity(last);
        for row in rows {
            let (cube_index, pos) = self.locate(row)?;
            let cube = &self.cubes[cube_index];
            let cell = &cube.shape[..last];
            match &first_cell {
                None => {
                    let region = match slice {
                        None => cell.iter().map(|&n| (0, n)).collect(),
                        Some(s) => resolve_slice(s, cell)?,
                    };
                    lo = region.iter().map(|&(a, _)| a).collect();
                    data.shape = region.iter().map(|&(_, n)| n).collect();
                    first_cell = Some(cell.to_vec());
                    // Every row's cell has this shape, so the output is
                    // allocated once at its size, not grown row by row.
                    cell_bytes = product(&data.shape) * native;
                    data.bytes = vec![0u8; (count as usize).saturating_mul(cell_bytes)];
                }
                Some(first) if first.as_slice() != cell => {
                    return err(format!(
                        "rows of {} differ in shape; read fewer rows at once",
                        desc.name
                    ));
                }
                Some(_) => {}
            }
            // The region of the cell to copy: first pixel `lo` and length
            // `len` per axis.
            let len = &data.shape;
            let file_index = cube
                .file
                .ok_or_else(|| MsError(format!("hypercube of {} has no file", desc.name)))?;
            let path = self
                .files
                .get(file_index)
                .and_then(|f| f.as_ref())
                .ok_or_else(|| {
                    MsError(format!(
                        "tile file {file_index} of {} is missing from the header",
                        desc.name
                    ))
                })?;
            if let std::collections::hash_map::Entry::Vacant(slot) = handles.entry(file_index) {
                slot.insert(open_data(path)?);
            }
            let file = handles.get_mut(&file_index).unwrap();
            if geometry_of != Some(cube_index) {
                column_at = self.offset_in_tile(col, cube);
                for i in 1..self.nrdim {
                    grid_stride[i] = grid_stride[i - 1] * cube.tiles_per_dim[i - 1];
                    pixel_stride[i] = pixel_stride[i - 1] * cube.tile[i - 1];
                    if i < last {
                        out_stride[i] = out_stride[i - 1] * len[i - 1];
                    }
                }
                let whole = (0..last).all(|i| lo[i] == 0 && len[i] == cell[i]);
                contiguous = whole
                    && (0..last).all(|i| cube.tiles_per_dim[i] == 1 && cube.tile[i] == cell[i]);
                t_lo.clear();
                t_lo.extend((0..last).map(|i| lo[i] / cube.tile[i]));
                t_hi.clear();
                t_hi.extend((0..last).map(|i| (lo[i] + len[i] - 1) / cube.tile[i]));
                let band_tiles = (0..last)
                    .map(|i| (t_hi[i] - t_lo[i] + 1) as usize)
                    .product::<usize>();
                capacity = tile_cache_capacity(band_tiles, cube.bucket_size);
                geometry_of = Some(cube_index);
            }
            let tile_last = (pos / cube.tile[last]) as usize;
            let in_tile_last = pos % cube.tile[last];
            let out_pixels = product(len);
            let out_at = done * cell_bytes;
            if data.bytes.len() < out_at + cell_bytes {
                data.bytes.resize(out_at + cell_bytes, 0);
            }
            let out = &mut data.bytes[out_at..out_at + cell_bytes];
            done += 1;
            // Visit every such tile (at the row's tile along the last axis)
            // and copy its block of the region as runs.
            tpos.clear();
            tpos.extend_from_slice(&t_lo);
            loop {
                let tile_nr = tile_last * grid_stride[last] as usize
                    + (0..last)
                        .map(|i| (tpos[i] * grid_stride[i]) as usize)
                        .sum::<usize>();
                let key = (cube_index, tile_nr);
                if !cache.contains_key(&key) {
                    if cache.len() >= capacity {
                        // Issue #242: drop the tiles of other row bands
                        // first; only when the current band alone fills the
                        // cache, all of them (the old rule).
                        let band = grid_stride[last] as usize;
                        let keys: Vec<_> = cache
                            .keys()
                            .filter(|&&(c, t)| c != cube_index || t / band != tile_last)
                            .copied()
                            .collect();
                        if keys.is_empty() {
                            spare.extend(cache.drain().map(|(_, tile)| tile));
                        } else {
                            spare.extend(keys.iter().filter_map(|k| cache.remove(k)));
                        }
                    }
                    let at = cube.file_offset + tile_nr as u64 * cube.bucket_size as u64;
                    let mut tile = spare.pop().unwrap_or_default();
                    read_at_into(file, at, cube.bucket_size, &mut tile)?;
                    TILE_READS.fetch_add(1, std::sync::atomic::Ordering::Relaxed);
                    cache.insert(key, tile);
                }
                let tile = &cache[&key][column_at..];
                let base = (in_tile_last * pixel_stride[last]) as usize;
                if contiguous {
                    copy_pixels(out, 0, tile, base, out_pixels, dtype, self.big)?;
                    break;
                }
                // The block of this tile within the region, per axis: its
                // first pixel in the cell and its length.
                b_start.clear();
                b_start.extend((0..last).map(|i| (tpos[i] * cube.tile[i]).max(lo[i])));
                b_len.clear();
                b_len.extend((0..last).map(|i| {
                    ((tpos[i] + 1) * cube.tile[i])
                        .min(lo[i] + len[i])
                        .min(cell[i])
                        - b_start[i]
                }));
                // Leading axes the block spans whole, in the tile and in the
                // output, are contiguous in both: one run covers them.
                let mut k = 1;
                let mut run = b_len[0];
                while k < last && b_len[k - 1] == cube.tile[k - 1] && b_len[k - 1] == len[k - 1] {
                    run *= b_len[k];
                    k += 1;
                }
                let run = run as usize;
                idx.clear();
                idx.resize(last, 0);
                loop {
                    let mut src = base;
                    let mut dst = 0usize;
                    for i in 0..last {
                        let step = if i >= k { idx[i] } else { 0 };
                        src += ((b_start[i] - tpos[i] * cube.tile[i] + step) * pixel_stride[i])
                            as usize;
                        dst += ((b_start[i] - lo[i] + step) * out_stride[i]) as usize;
                    }
                    copy_pixels(out, dst, tile, src, run, dtype, self.big)?;
                    let mut i = k;
                    while i < last {
                        idx[i] += 1;
                        if idx[i] < b_len[i] {
                            break;
                        }
                        idx[i] = 0;
                        i += 1;
                    }
                    if i >= last {
                        break;
                    }
                }
                let mut i = 0;
                while i < last {
                    tpos[i] += 1;
                    if tpos[i] <= t_hi[i] {
                        break;
                    }
                    tpos[i] = t_lo[i];
                    i += 1;
                }
                if i >= last {
                    break;
                }
            }
        }
        data.bytes.truncate(done * cell_bytes);
        Ok(data)
    }

    /// `read` of a column for rows in ascending order, with no tile
    /// buffer (#439). Consecutive rows that share a hypercube and a tile
    /// along the last axis form a group; each tile the region intersects is
    /// read once per group, and its bytes of the region go straight to their
    /// places in the output (`read_pieces`: one vectored read on Unix), so
    /// no tile is allocated, zero-filled or copied, and only the span of
    /// the tile between the first and the last byte needed is read. Values
    /// of the other byte order are swapped in the output afterwards.
    /// Booleans (#461), bit packed, are read the same way in units of bits:
    /// the span of bytes holding a tile's bits for the group is read once
    /// into a reused buffer and each piece unpacked from it straight into
    /// the output (`unpack_pieces`), with no tile cache and no tile copy.
    /// The output is the one `read_cached` gives, byte for byte.
    fn read_ascending(
        &self,
        desc: &ColumnDesc,
        col: usize,
        rows: &[u64],
        slice: Option<&[(i64, i64)]>,
    ) -> Result<ColumnData> {
        let dtype = self.columns[col];
        let mut data = ColumnData {
            dtype: Some(dtype),
            nrows: rows.len() as u64,
            ..Default::default()
        };
        let located = rows
            .iter()
            .map(|&row| self.locate(row))
            .collect::<Result<Vec<_>>>()?;
        let Some(&(first, _)) = located.first() else {
            return Ok(data);
        };
        let last = self.nrdim - 1;
        // Before the output is allocated: a damaged hypercube has no size.
        let cell = &self.tiled_cube(desc, first)?.shape[..last];
        let region: Vec<(i64, i64)> = match slice {
            None => cell.iter().map(|&n| (0, n)).collect(),
            Some(s) => resolve_slice(s, cell)?,
        };
        data.shape = region.iter().map(|&(_, n)| n).collect();
        let cell_bytes = product(&data.shape) * dtype.native_size();
        // Every byte is written below; zeroed only because safe Rust has no
        // uninitialised read target.
        data.bytes = vec![0u8; located.len().saturating_mul(cell_bytes)];
        // #637: a large read in pieces of whole tiles along the last axis,
        // one per thread, each with its own file handle and its own part of
        // the output; the first error in row order is the one returned. The
        // size is looked at first: asking rayon for its threads starts them.
        // A damaged row map or hypercube also stays on this thread, which
        // meets the rows, and so their errors, in order.
        let threads = if data.bytes.len() < 2 * READ_PIECE_BYTES || forked() {
            1
        } else {
            rayon::current_num_threads().min(READ_THREADS)
        };
        if threads == 1 || !self.sound(&located, cell) {
            self.read_piece(desc, col, &located, cell, &region, &mut data.bytes)?;
            return Ok(data);
        }
        let piece = data.bytes.len().div_ceil(threads).max(READ_PIECE_BYTES);
        let tile_of = |&(cube, pos): &(usize, i64)| (cube, pos / self.cubes[cube].tile[last]);
        let mut pieces: Vec<ReadPiece<'_>> = Vec::new();
        let (mut rows_left, mut out_left) = (&located[..], &mut data.bytes[..]);
        while !rows_left.is_empty() {
            let mut n = piece.div_ceil(cell_bytes).min(rows_left.len());
            while n < rows_left.len() && tile_of(&rows_left[n]) == tile_of(&rows_left[n - 1]) {
                n += 1;
            }
            let (these, more) = rows_left.split_at(n);
            let (out, rest) = std::mem::take(&mut out_left).split_at_mut(n * cell_bytes);
            pieces.push((these, out));
            (rows_left, out_left) = (more, rest);
        }
        let done: Vec<Result<()>> = pieces
            .into_par_iter()
            .map(|(rows, out)| self.read_piece(desc, col, rows, cell, &region, out))
            .collect();
        done.into_iter().collect::<Result<()>>()?;
        Ok(data)
    }

    /// Hypercube `index`, or an error if a damaged header does not have it
    /// or gives it tiles of no size.
    fn tiled_cube(&self, desc: &ColumnDesc, index: usize) -> Result<&Cube> {
        self.cubes
            .get(index)
            .filter(|c| {
                c.shape.len() == self.nrdim
                    && c.tile.len() == self.nrdim
                    && c.tile.iter().all(|&n| n > 0)
            })
            .ok_or_else(|| {
                MsError(format!(
                    "hypercube {index} of {} is missing or has no tiles",
                    desc.name
                ))
            })
    }

    /// Whether every row at `located` lies in a hypercube with cells of
    /// shape `cell`, tiles of some size and a file: nothing that
    /// `read_piece` can fail on before it opens a file.
    fn sound(&self, located: &[(usize, i64)], cell: &[i64]) -> bool {
        let last = cell.len();
        let mut checked = None;
        located.iter().all(|&(index, pos)| {
            let Some(cube) = self.cubes.get(index) else {
                return false;
            };
            if checked != Some(index) {
                let file = cube.file.and_then(|f| self.files.get(f));
                if cube.shape.len() != last + 1
                    || cube.shape[..last] != *cell
                    || cube.tile.len() != last + 1
                    || cube.tile.iter().any(|&n| n < 1)
                    || !file.is_some_and(|f| f.is_some())
                {
                    return false;
                }
                checked = Some(index);
            }
            (0..cube.shape[last]).contains(&pos)
        })
    }

    /// `read_ascending` of the rows at `located` into `out`, which holds
    /// exactly their cells: `first` is the cell shape every row must have
    /// and `region` the first pixel and length per axis read of it.
    fn read_piece(
        &self,
        desc: &ColumnDesc,
        col: usize,
        located: &[(usize, i64)],
        first: &[i64],
        region: &[(i64, i64)],
        out: &mut [u8],
    ) -> Result<()> {
        let dtype = self.columns[col];
        let bits = dtype == DataType::Bool;
        // Units of the runs and pieces: bytes for numbers, in the tile and
        // in the output alike; for booleans bits in the tile and bytes (one
        // per value) in the output, so one pixel is one unit on both sides.
        let size = if bits { 1 } else { dtype.size() };
        let last = self.nrdim - 1;
        let lo: Vec<i64> = region.iter().map(|&(a, _)| a).collect();
        let len: Vec<i64> = region.iter().map(|&(_, n)| n).collect();
        let cell_bytes = product(&len) * size;
        let mut handles: HashMap<usize, File> = HashMap::new();
        // What depends on the hypercube only, as in `read_cached`.
        let mut geometry_of: Option<usize> = None;
        let mut grid_stride = vec![1i64; self.nrdim];
        let mut pixel_stride = vec![1i64; self.nrdim];
        let mut out_stride = vec![1i64; last];
        let mut column_at = 0usize;
        let mut column_bytes = 0usize;
        let mut t_lo: Vec<i64> = Vec::with_capacity(last);
        let mut t_hi: Vec<i64> = Vec::with_capacity(last);
        // Per-tile scratch, reused: the tile's position in the grid, its
        // block of the region, the block's runs (byte offsets in the tile
        // row and in the cell, length; the same for every row) and the
        // pieces of the group's rows (byte offsets in the column's part of
        // the tile and in the output, length).
        let mut tpos: Vec<i64> = Vec::with_capacity(last);
        let mut b_start: Vec<i64> = Vec::with_capacity(last);
        let mut b_len: Vec<i64> = Vec::with_capacity(last);
        let mut idx: Vec<i64> = Vec::with_capacity(last);
        let mut runs: Vec<(usize, usize, usize)> = Vec::new();
        let mut pieces: Vec<(usize, usize, usize)> = Vec::new();
        let mut scratch: Vec<u8> = Vec::new();
        let mut g = 0;
        while g < located.len() {
            let (cube_index, pos) = located[g];
            let cube = self.tiled_cube(desc, cube_index)?;
            let cell = &cube.shape[..last];
            let tile_last = pos / cube.tile[last];
            // The group: rows of this hypercube in this tile along the last
            // axis, positions ascending.
            let mut end = g + 1;
            while end < located.len()
                && located[end].0 == cube_index
                && located[end].1 / cube.tile[last] == tile_last
                && located[end].1 > located[end - 1].1
            {
                end += 1;
            }
            if cell != first {
                return err(format!(
                    "rows of {} differ in shape; read fewer rows at once",
                    desc.name
                ));
            }
            let file_index = cube
                .file
                .ok_or_else(|| MsError(format!("hypercube of {} has no file", desc.name)))?;
            let path = self
                .files
                .get(file_index)
                .and_then(|f| f.as_ref())
                .ok_or_else(|| {
                    MsError(format!(
                        "tile file {file_index} of {} is missing from the header",
                        desc.name
                    ))
                })?;
            if let std::collections::hash_map::Entry::Vacant(slot) = handles.entry(file_index) {
                slot.insert(open_path(path)?);
            }
            let file = handles.get_mut(&file_index).unwrap();
            if geometry_of != Some(cube_index) {
                column_at = self.offset_in_tile(col, cube);
                // The column's extent in a tile, in units (bits for booleans).
                column_bytes = if bits {
                    cube.tile_pixels
                } else {
                    tile_bytes(dtype, cube.tile_pixels)
                };
                for i in 1..self.nrdim {
                    grid_stride[i] = grid_stride[i - 1] * cube.tiles_per_dim[i - 1];
                    pixel_stride[i] = pixel_stride[i - 1] * cube.tile[i - 1];
                    if i < last {
                        out_stride[i] = out_stride[i - 1] * len[i - 1];
                    }
                }
                t_lo.clear();
                t_lo.extend((0..last).map(|i| lo[i] / cube.tile[i]));
                t_hi.clear();
                t_hi.extend((0..last).map(|i| (lo[i] + len[i] - 1) / cube.tile[i]));
                geometry_of = Some(cube_index);
            }
            tpos.clear();
            tpos.extend_from_slice(&t_lo);
            loop {
                let tile_nr = tile_last as usize * grid_stride[last] as usize
                    + (0..last)
                        .map(|i| (tpos[i] * grid_stride[i]) as usize)
                        .sum::<usize>();
                // The block of this tile within the region, and its runs,
                // as `read_cached` walks them (in increasing pixel order in
                // the tile and in the cell).
                b_start.clear();
                b_start.extend((0..last).map(|i| (tpos[i] * cube.tile[i]).max(lo[i])));
                b_len.clear();
                b_len.extend((0..last).map(|i| {
                    ((tpos[i] + 1) * cube.tile[i])
                        .min(lo[i] + len[i])
                        .min(cell[i])
                        - b_start[i]
                }));
                let mut k = 1;
                let mut run = b_len[0];
                while k < last && b_len[k - 1] == cube.tile[k - 1] && b_len[k - 1] == len[k - 1] {
                    run *= b_len[k];
                    k += 1;
                }
                runs.clear();
                idx.clear();
                idx.resize(last, 0);
                loop {
                    let mut src = 0usize;
                    let mut dst = 0usize;
                    for i in 0..last {
                        let step = if i >= k { idx[i] } else { 0 };
                        src += ((b_start[i] - tpos[i] * cube.tile[i] + step) * pixel_stride[i])
                            as usize;
                        dst += ((b_start[i] - lo[i] + step) * out_stride[i]) as usize;
                    }
                    runs.push((src * size, dst * size, run as usize * size));
                    let mut i = k;
                    while i < last {
                        idx[i] += 1;
                        if idx[i] < b_len[i] {
                            break;
                        }
                        idx[i] = 0;
                        i += 1;
                    }
                    if i >= last {
                        break;
                    }
                }
                // The group's pieces, adjacent ones merged (a tile that
                // holds whole cells of consecutive rows is one piece).
                pieces.clear();
                for (r, &(_, pos)) in located[g..end].iter().enumerate() {
                    let base = ((pos % cube.tile[last]) * pixel_stride[last]) as usize * size;
                    let out_at = (g + r) * cell_bytes;
                    for &(src, dst, n) in &runs {
                        let (src, dst) = (base + src, out_at + dst);
                        if src + n > column_bytes {
                            return err("tile overrun");
                        }
                        match pieces.last_mut() {
                            Some(p) if p.0 + p.2 == src && p.1 + p.2 == dst => p.2 += n,
                            _ => pieces.push((src, dst, n)),
                        }
                    }
                }
                let at =
                    cube.file_offset + tile_nr as u64 * cube.bucket_size as u64 + column_at as u64;
                let limit = if bits {
                    8 * READ_GAP_BYTES
                } else {
                    READ_GAP_BYTES
                };
                let mut left = &pieces[..];
                while !left.is_empty() {
                    let (near, more) = near_pieces(left, limit);
                    if bits {
                        unpack_pieces(file, at, near, out, &mut scratch)
                    } else {
                        read_pieces(file, at, near, out, &mut scratch)
                    }
                    .map_err(|e| MsError(format!("{}: {e}", path.display())))?;
                    left = more;
                }
                let mut i = 0;
                while i < last {
                    tpos[i] += 1;
                    if tpos[i] <= t_hi[i] {
                        break;
                    }
                    tpos[i] = t_lo[i];
                    i += 1;
                }
                if i >= last {
                    break;
                }
            }
            g = end;
        }
        if self.big != cfg!(target_endian = "big") && size > 1 {
            for unit in out.chunks_exact_mut(dtype.swap_unit()) {
                unit.reverse();
            }
        }
        Ok(())
    }
}

/// Read the pieces `pieces` of the bytes from `at` of `file` into `out`:
/// each `(src, dst, n)` is `n` bytes at `at + src` going to `out[dst..]`,
/// both offsets increasing and the pieces disjoint (#439). One read covers
/// the span from the first piece's first byte to the last piece's last
/// byte. On Unix it is vectored, scattering straight into `out` with the
/// gaps between pieces read into `scratch`; elsewhere the span is read into
/// `scratch` and the pieces copied out, or, with `SNEL_READ_SCATTER=1`
/// (#462, off by default), each piece is read straight into its place
/// (`read_pieces_direct`). A short read is an error with the message of
/// `read_at`.
fn read_pieces(
    file: &mut File,
    at: u64,
    pieces: &[(usize, usize, usize)],
    out: &mut [u8],
    scratch: &mut Vec<u8>,
) -> Result<()> {
    let (Some(&(first, _, _)), Some(&(end_src, _, end_n))) = (pieces.first(), pieces.last()) else {
        return Ok(());
    };
    let span = (end_src + end_n)
        .checked_sub(first)
        .ok_or_else(|| MsError("tile pieces out of order".into()))?;
    let offset = at + first as u64;
    #[cfg(unix)]
    {
        use std::io::IoSliceMut;
        let wanted: usize = pieces.iter().map(|p| p.2).sum();
        let gap_bytes = span
            .checked_sub(wanted)
            .ok_or_else(|| MsError("tile pieces overlap".into()))?;
        if scratch.len() < gap_bytes {
            scratch.resize(gap_bytes, 0);
        }
        // Carve `out` and `scratch` into the read's targets in file order.
        let mut slices: Vec<IoSliceMut<'_>> = Vec::with_capacity(2 * pieces.len());
        let mut rest: &mut [u8] = out;
        let mut rest_at = 0usize;
        let mut gaps: &mut [u8] = scratch;
        let mut src_at = first;
        for &(src, dst, n) in pieces {
            if src < src_at || dst < rest_at || dst + n > rest_at + rest.len() {
                return err("tile pieces out of order");
            }
            if src > src_at {
                let (gap, more) = std::mem::take(&mut gaps).split_at_mut(src - src_at);
                gaps = more;
                slices.push(IoSliceMut::new(gap));
            }
            let (_, tail) = std::mem::take(&mut rest).split_at_mut(dst - rest_at);
            let (piece, tail) = tail.split_at_mut(n);
            rest = tail;
            rest_at = dst + n;
            src_at = src + n;
            slices.push(IoSliceMut::new(piece));
        }
        file.seek(SeekFrom::Start(offset))?;
        let mut targets: &mut [IoSliceMut<'_>] = &mut slices;
        let mut done = 0usize;
        while done < span {
            match file.read_vectored(targets) {
                Ok(0) => {
                    return err(format!(
                        "read of {span} bytes at {offset} failed: failed to fill whole buffer"
                    ));
                }
                Ok(n) => {
                    done += n;
                    IoSliceMut::advance_slices(&mut targets, n);
                }
                Err(e) if e.kind() == std::io::ErrorKind::Interrupted => {}
                Err(e) => {
                    return err(format!("read of {span} bytes at {offset} failed: {e}"));
                }
            }
        }
    }
    #[cfg(not(unix))]
    if read_directly(direct_share(), pieces.iter().map(|p| p.2).sum(), span) {
        read_pieces_direct(file, at, pieces, out, span)?;
    } else {
        read_at_into(file, offset, span, scratch)?;
        let mut rest_at = 0usize;
        let mut src_at = first;
        for &(src, dst, n) in pieces {
            if src < src_at || dst < rest_at {
                return err("tile pieces out of order");
            }
            let to = out
                .get_mut(dst..dst + n)
                .ok_or_else(|| MsError("tiled cell overrun".into()))?;
            to.copy_from_slice(&scratch[src - first..src - first + n]);
            rest_at = dst + n;
            src_at = src + n;
        }
    }
    Ok(())
}

/// When `read_pieces` reads a tile's pieces straight into the output off
/// Unix (`SNEL_READ_SCATTER`, read once per process; [`scatter_share`]).
/// Off by default: the span is read whole and the pieces copied out. Either
/// way the output bytes are equal; only the number of reads and copies
/// differs.
#[cfg_attr(unix, allow(dead_code))]
fn direct_share() -> Option<f64> {
    static SHARE: std::sync::OnceLock<Option<f64>> = std::sync::OnceLock::new();
    *SHARE.get_or_init(|| scatter_share(crate::legacy::var("SNEL_READ_SCATTER").ok().as_deref()))
}

/// The share of a tile's span at or under which the pieces are read
/// directly, from the value of `SNEL_READ_SCATTER`: unset, `0` or anything
/// else unknown never (None); `1` always (#462); `auto` at half the span or
/// less, `auto:<share>` at that share (a number from 0 to 1; #529). Glacier's
/// #462 timing: direct reads were 30 % faster on a quarter of the channels
/// and 2.35x slower on whole cells, where the pieces cover the span.
pub(crate) fn scatter_share(value: Option<&str>) -> Option<f64> {
    match value? {
        "1" => Some(f64::INFINITY),
        "auto" => Some(0.5),
        v => v
            .strip_prefix("auto:")
            .and_then(|s| s.parse::<f64>().ok())
            .filter(|s| (0.0..=1.0).contains(s)),
    }
}

/// Whether pieces of `wanted` bytes in a span of `span` bytes are read
/// directly under `share` ([`scatter_share`]).
#[cfg_attr(unix, allow(dead_code))]
fn read_directly(share: Option<f64>, wanted: usize, span: usize) -> bool {
    share.is_some_and(|s| wanted as f64 <= s * span as f64)
}

/// Fill `buf` from `offset` of `file` with positioned reads (`pread` on
/// Unix, `ReadFile` with an offset on Windows; the Windows call also moves
/// the file position, which every reader here sets before it reads). The
/// error carries the span message of `read_pieces`.
#[cfg_attr(unix, allow(dead_code))]
fn read_exact_at(
    file: &File,
    mut offset: u64,
    mut buf: &mut [u8],
    span: usize,
    span_at: u64,
) -> Result<()> {
    while !buf.is_empty() {
        #[cfg(unix)]
        let got = std::os::unix::fs::FileExt::read_at(file, buf, offset);
        #[cfg(windows)]
        let got = std::os::windows::fs::FileExt::seek_read(file, buf, offset);
        #[cfg(not(any(unix, windows)))]
        let got: std::io::Result<usize> = {
            let mut f = file;
            f.seek(SeekFrom::Start(offset)).and_then(|_| f.read(buf))
        };
        match got {
            Ok(0) => {
                return err(format!(
                    "read of {span} bytes at {span_at} failed: failed to fill whole buffer"
                ));
            }
            Ok(n) => {
                buf = &mut buf[n..];
                offset += n as u64;
            }
            Err(e) if e.kind() == std::io::ErrorKind::Interrupted => {}
            Err(e) => return err(format!("read of {span} bytes at {span_at} failed: {e}")),
        }
    }
    Ok(())
}

/// The `SNEL_READ_SCATTER=1` path of `read_pieces` (#462): no scratch span
/// and no copy, one positioned read per run of pieces that are adjacent
/// both in the file and in `out`, straight into `out`. The gaps are not
/// read. A piece past the end of the file is the short read of the whole
/// span, with the same message as the span read; the pieces are checked
/// for order before anything is read, as the span path checks them.
#[cfg_attr(unix, allow(dead_code))]
fn read_pieces_direct(
    file: &File,
    at: u64,
    pieces: &[(usize, usize, usize)],
    out: &mut [u8],
    span: usize,
) -> Result<()> {
    let Some(&(first, _, _)) = pieces.first() else {
        return Ok(());
    };
    // Runs of pieces contiguous in the file and in `out`: (src, dst, n).
    let mut runs: Vec<(usize, usize, usize)> = Vec::with_capacity(pieces.len());
    let (mut src_at, mut rest_at) = (first, 0usize);
    for &(src, dst, n) in pieces {
        if src < src_at || dst < rest_at {
            return err("tile pieces out of order");
        }
        if dst + n > out.len() {
            return err("tiled cell overrun");
        }
        match runs.last_mut() {
            Some(run) if run.0 + run.2 == src && run.1 + run.2 == dst => run.2 += n,
            _ => runs.push((src, dst, n)),
        }
        src_at = src + n;
        rest_at = dst + n;
    }
    let span_at = at + first as u64;
    for (src, dst, n) in runs {
        read_exact_at(file, at + src as u64, &mut out[dst..dst + n], span, span_at)?;
    }
    Ok(())
}

/// Read the boolean pieces `pieces` of the bit-packed column bytes from
/// `at` of `file` into `out` (#461): each `(src, dst, n)` is `n` values from
/// bit `src` (least significant first) going to `out[dst..]`, one byte of 0
/// or 1 per value, both offsets increasing. One read covers the bytes from
/// the first piece's first bit to the last piece's last bit, into
/// `scratch` (reused, so neither allocated nor zero-filled once it has
/// grown), and each piece is unpacked from it (`unpack_bits`). A short read
/// is an error with the message of `read_at`.
fn unpack_pieces(
    file: &mut File,
    at: u64,
    pieces: &[(usize, usize, usize)],
    out: &mut [u8],
    scratch: &mut Vec<u8>,
) -> Result<()> {
    let (Some(&(first, _, _)), Some(&(end_src, _, end_n))) = (pieces.first(), pieces.last()) else {
        return Ok(());
    };
    let (b0, b1) = (first / 8, (end_src + end_n).div_ceil(8));
    if b1 < b0 {
        return err("tile pieces out of order");
    }
    read_at_into(file, at + b0 as u64, b1 - b0, scratch)?;
    let (mut src_at, mut dst_at) = (first, 0usize);
    for &(src, dst, n) in pieces {
        if src < src_at || dst < dst_at {
            return err("tile pieces out of order");
        }
        let to = out
            .get_mut(dst..dst + n)
            .ok_or_else(|| MsError("tiled cell overrun".into()))?;
        unpack_bits(to, scratch, src - b0 * 8)?;
        src_at = src + n;
        dst_at = dst + n;
    }
    Ok(())
}

/// Each byte's eight bits, least significant first, as eight bytes of 0 or
/// 1 in a little-endian `u64`.
const BIT_BYTES: [u64; 256] = {
    let mut table = [0u64; 256];
    let mut b = 0;
    while b < 256 {
        let mut v = 0u64;
        let mut k = 0;
        while k < 8 {
            v |= (((b >> k) & 1) as u64) << (8 * k);
            k += 1;
        }
        table[b] = v;
        b += 1;
    }
    table
};

/// `out.len()` booleans stored as bits from bit `bit0` of `src`, least
/// significant first, unpacked into `out` as bytes of 0 or 1 (as
/// `bits_into` decodes them): bit by bit up to a byte boundary and at the
/// end, eight at a time from a table in between (#461).
fn unpack_bits(out: &mut [u8], src: &[u8], bit0: usize) -> Result<()> {
    let count = out.len();
    if count == 0 {
        return Ok(());
    }
    if bit0 + count > src.len() * 8 {
        return err("truncated boolean bits");
    }
    let mut k = 0;
    let mut bit = bit0;
    while k < count && !bit.is_multiple_of(8) {
        out[k] = (src[bit / 8] >> (bit % 8)) & 1;
        k += 1;
        bit += 1;
    }
    let whole = (count - k) / 8;
    let from = &src[bit / 8..bit / 8 + whole];
    for (to, &byte) in out[k..k + 8 * whole]
        .as_chunks_mut::<8>()
        .0
        .iter_mut()
        .zip(from)
    {
        to.copy_from_slice(&BIT_BYTES[byte as usize].to_le_bytes());
    }
    k += 8 * whole;
    bit += 8 * whole;
    while k < count {
        out[k] = (src[bit / 8] >> (bit % 8)) & 1;
        k += 1;
        bit += 1;
    }
    Ok(())
}

/// A cell slice (first pixel and length per axis, casacore order; a
/// negative length runs to the end of the axis) checked against a cell of
/// `shape`, with the lengths resolved. A slice of fewer axes than the cell
/// cuts its last axes (NumPy's first cell axes) and keeps the others whole.
fn resolve_slice(slice: &[(i64, i64)], shape: &[i64]) -> Result<Vec<(i64, i64)>> {
    if slice.len() > shape.len() || slice.is_empty() {
        return err(format!(
            "a slice of {} axes for cells of {} axes",
            slice.len(),
            shape.len()
        ));
    }
    let full: Vec<(i64, i64)> = std::iter::repeat_n((0, -1), shape.len() - slice.len())
        .chain(slice.iter().copied())
        .collect();
    let mut out = Vec::with_capacity(shape.len());
    for (i, (&(start, n), &size)) in full.iter().zip(shape).enumerate() {
        let n = if n < 0 { size - start } else { n };
        if start < 0 || n < 1 || start + n > size {
            return err(format!(
                "slice {start}+{n} of axis {i} is outside a cell of {size}"
            ));
        }
        out.push((start, n));
    }
    Ok(out)
}

/// Cells read whole (`data`, `nrows` of `data.shape`) cut to `slice`: the
/// cut of managers that read whole cells.
pub(crate) fn cut_cells(data: ColumnData, slice: &[(i64, i64)]) -> Result<ColumnData> {
    let slice = resolve_slice(slice, &data.shape)?;
    let shape = data.shape.clone();
    let len: Vec<i64> = slice.iter().map(|&(_, n)| n).collect();
    let ndim = shape.len();
    let in_pixels = product(&shape);
    let out_pixels = product(&len);
    let mut in_stride = vec![1usize; ndim];
    for i in 1..ndim {
        in_stride[i] = in_stride[i - 1] * shape[i - 1] as usize;
    }
    let run = len[0] as usize;
    let mut out = ColumnData {
        dtype: data.dtype,
        nrows: data.nrows,
        shape: len.clone(),
        ..Default::default()
    };
    // Strings cut element by element, numbers as byte runs along axis 0.
    let strings = data.dtype.is_none() || data.dtype == Some(DataType::Str);
    let size = if strings {
        0
    } else {
        data.dtype.unwrap().native_size()
    };
    if strings {
        out.strings.reserve(data.nrows as usize * out_pixels);
    } else {
        out.bytes.reserve(data.nrows as usize * out_pixels * size);
    }
    for r in 0..data.nrows as usize {
        let cell0 = r * in_pixels;
        let mut idx = vec![0i64; ndim];
        loop {
            let mut at = cell0 + slice[0].0 as usize;
            for i in 1..ndim {
                at += (slice[i].0 + idx[i]) as usize * in_stride[i];
            }
            if strings {
                out.strings
                    .extend(data.strings[at..at + run].iter().cloned());
            } else {
                out.bytes
                    .extend_from_slice(&data.bytes[at * size..(at + run) * size]);
            }
            let mut i = 1;
            while i < ndim {
                idx[i] += 1;
                if idx[i] < len[i] {
                    break;
                }
                idx[i] = 0;
                i += 1;
            }
            if i >= ndim {
                break;
            }
        }
    }
    Ok(out)
}

/// Copy `count` pixels from pixel `src` of a tile's column data into pixel
/// `dst` of a native cell buffer (booleans from bits to bytes).
fn copy_pixels(
    out: &mut [u8],
    dst: usize,
    tile: &[u8],
    src: usize,
    count: usize,
    dtype: DataType,
    big: bool,
) -> Result<()> {
    if dtype == DataType::Bool {
        // Bits to bytes straight into the cell, as `bits_into` decodes them
        // (no buffer per run, #439; eight at a time, #461).
        if count > 0 && src + count > tile.len() * 8 {
            return err("truncated boolean bits");
        }
        let to = out
            .get_mut(dst..dst + count)
            .ok_or_else(|| MsError("tiled cell overrun".into()))?;
        return unpack_bits(to, tile, src);
    }
    let size = dtype.size();
    let from = tile
        .get(src * size..(src + count) * size)
        .ok_or_else(|| MsError("tile overrun".into()))?;
    let to = out
        .get_mut(dst * size..(dst + count) * size)
        .ok_or_else(|| MsError("tiled cell overrun".into()))?;
    to.copy_from_slice(from);
    if big != cfg!(target_endian = "big") && size > 1 {
        for unit in to.chunks_exact_mut(dtype.swap_unit()) {
            unit.reverse();
        }
    }
    Ok(())
}

/// Bytes a column's values occupy in a tile of `pixels` pixels.
fn tile_bytes(dtype: DataType, pixels: usize) -> usize {
    match dtype {
        DataType::Bool => pixels.div_ceil(8),
        dt => dt.size() * pixels,
    }
}

// ---------------------------------------------------------------------------
// The table.

enum Manager {
    Ssm(Ssm),
    Ism(Ism),
    Tsm(Tsm),
    Unsupported(String),
}

struct ManagerSlot {
    seq: u32,
    kind: String,
    manager: Manager,
}

struct TableFiles {
    dir: PathBuf,
    little: bool,
    nrows: u64,
}

impl TableFiles {
    fn file(&self, seq: u32, suffix: &str) -> PathBuf {
        self.dir.join(format!("table.f{seq}{suffix}"))
    }
}

/// An opened casacore table (one directory with `table.dat`).
pub struct Table {
    pub path: PathBuf,
    pub nrows: u64,
    pub little_endian: bool,
    pub columns: Vec<ColumnDesc>,
    managers: Vec<ManagerSlot>,
    /// (manager slot, column index within the manager) per table column.
    binding: Vec<(usize, usize)>,
}

impl Table {
    pub fn open(path: impl AsRef<Path>) -> Result<Self> {
        Self::open_with_rows(path, None)
    }

    /// Open with a known row count instead of the one in `table.lock`. The
    /// table writer reads its own table this way: opening and closing
    /// `table.lock` would drop the process's fcntl locks on it (POSIX).
    pub fn open_with_rows(path: impl AsRef<Path>, rows: Option<u64>) -> Result<Self> {
        let dir = path.as_ref().to_path_buf();
        let bytes = std::fs::read(dir.join("table.dat"))
            .map_err(|e| MsError(format!("{}: {e}", dir.join("table.dat").display())))?;
        let mut c = Cursor::new(&bytes, true);
        c.magic()?;
        let table = c.start_expect("Table")?;
        if table.version > 3 {
            return err(format!(
                "table.dat version {} is not supported",
                table.version
            ));
        }
        let nrows = if table.version > 2 {
            c.u64()?
        } else {
            u64::from(c.u32()?)
        };
        // Rows added after table.dat was written are counted in the sync
        // record of table.lock (read, never written); 0 there means use
        // table.dat, as PlainTable does.
        let synced = match rows {
            Some(n) => Some(n),
            None => lock_sync_rows(&dir)?,
        };
        let nrows = match synced {
            Some(n) if n > 0 => n,
            _ => nrows,
        };
        let format = c.u32()?;
        let little = format != 0;
        let kind = c.string()?;
        if kind != "PlainTable" {
            return err(format!("table type {kind} is not supported"));
        }
        // TableDesc: name, version, comment, keywords, private keywords, columns.
        let desc = c.start_expect("TableDesc")?;
        let _name = c.string()?;
        let _version = c.string()?;
        let _comment = c.string()?;
        c.skip_object()?;
        if desc.version != 1 {
            c.skip_object()?;
        }
        let ncol = c.u32()? as usize;
        let mut columns = Vec::with_capacity(ncol);
        for _ in 0..ncol {
            let _version = c.u32()?;
            let class = c.string()?;
            let _base_version = c.u32()?;
            let name = c.string()?;
            let _comment = c.string()?;
            let manager_type = c.string()?;
            let manager_name = c.string()?;
            let dtype = DataType::from_code(c.i32()?)?;
            let option = c.i32()?;
            let ndim = c.i32()?;
            let is_array = class.starts_with("ArrayColumnDesc");
            if !is_array && !class.starts_with("ScalarColumnDesc") {
                return err(format!("column class {class} of {name} is not supported"));
            }
            let shape = if is_array { c.iposition()? } else { Vec::new() };
            let max_length = c.u32()?;
            c.skip_object()?; // keywords
            let _desc_version = c.u32()?;
            if is_array {
                c.bool()?;
            } else {
                // The default value, one value of the type.
                match dtype {
                    DataType::Str => {
                        c.string()?;
                    }
                    DataType::Bool => {
                        c.u8()?;
                    }
                    dt => {
                        c.take(dt.size())?;
                    }
                }
            }
            let fixed_shape = !shape.is_empty() && option & 4 != 0;
            columns.push(ColumnDesc {
                name,
                dtype,
                is_array,
                option,
                ndim,
                shape,
                fixed_shape,
                max_length,
                manager_type,
                manager_name,
                manager_seq: 0,
            });
        }
        c.end(&desc);
        if table.version == 1 {
            c.skip_object()?; // keywords kept outside the description
        }
        // ColumnSet: version, storage option, data managers, column bindings.
        let first = c.i32()?;
        let set_version = if first < 0 {
            let v = -first;
            if v <= 2 {
                c.u32()?;
            } else {
                c.u64()?;
            }
            v
        } else {
            1
        };
        if set_version >= 3 {
            // StorageOption (option, buffer size): MultiFile tables fail later
            // when their `table.fN` files are missing.
            let _option = c.i32()?;
            let _buffer = c.i32()?;
        }
        let _nr_managers = c.u32()?;
        let n = c.u32()? as usize;
        let mut managers_raw = Vec::with_capacity(n);
        for _ in 0..n {
            let kind = c.string()?;
            let seq = c.u32()?;
            managers_raw.push((kind, seq));
        }
        for column in columns.iter_mut() {
            let _version = c.u32()?;
            let _original_name = c.string()?;
            let _derived_version = c.u32()?;
            column.manager_seq = c.u32()?;
            if column.is_array && c.bool()? {
                let shape = c.iposition()?;
                if column.shape.is_empty() {
                    column.shape = shape;
                }
                column.fixed_shape = !column.shape.is_empty();
            }
        }
        let mut blobs = Vec::with_capacity(n);
        for _ in 0..n {
            let len = c.u32()? as usize;
            blobs.push(c.take(len)?.to_vec());
        }
        let files = TableFiles {
            dir: dir.clone(),
            little,
            nrows,
        };
        let mut managers = Vec::with_capacity(n);
        let mut binding = vec![(usize::MAX, usize::MAX); columns.len()];
        for (slot, ((kind, seq), blob)) in managers_raw.into_iter().zip(blobs).enumerate() {
            let mine: Vec<usize> = (0..columns.len())
                .filter(|&i| columns[i].manager_seq == seq)
                .collect();
            for (k, &i) in mine.iter().enumerate() {
                binding[i] = (slot, k);
            }
            let descs: Vec<&ColumnDesc> = mine.iter().map(|&i| &columns[i]).collect();
            let manager = match kind.as_str() {
                "StandardStMan" => Manager::Ssm(Ssm::open(&files, seq, &blob, &descs)?),
                "IncrementalStMan" => match Ism::open(&files, seq, &blob, &descs) {
                    Ok(ism) => Manager::Ism(ism),
                    Err(e) => Manager::Unsupported(e.0),
                },
                "TiledShapeStMan" | "TiledColumnStMan" | "TiledCellStMan" => {
                    Manager::Tsm(Tsm::open(&files, seq, &kind, &descs).map_err(|e| {
                        let names = descs.iter().map(|d| d.name.as_str()).collect::<Vec<_>>();
                        let path = files.file(seq, "");
                        MsError(format!("{} ({}): {e}", names.join(", "), path.display()))
                    })?)
                }
                other => Manager::Unsupported(format!("storage manager {other} is not supported")),
            };
            managers.push(ManagerSlot { seq, kind, manager });
        }
        Ok(Table {
            path: dir,
            nrows,
            little_endian: little,
            columns,
            managers,
            binding,
        })
    }

    pub fn column(&self, name: &str) -> Result<usize> {
        self.columns
            .iter()
            .position(|c| c.name == name)
            .ok_or_else(|| MsError(format!("column {name} does not exist")))
    }

    /// Check the cell's assignment without reading array values. A defined
    /// cell can still fail to read, e.g. if its tile is truncated (#645).
    pub fn cell_defined(&self, name: &str, row: u64) -> Result<bool> {
        let index = self.column(name)?;
        if row >= self.nrows {
            return err(format!("{name}: row {row} outside the table"));
        }
        let (slot, col) = self.binding[index];
        match &self.managers[slot].manager {
            Manager::Tsm(t) => Ok(t.cell_location(row).is_some()),
            Manager::Ssm(s) => {
                let kind = &s.columns[col].kind;
                if !matches!(kind, SsmKind::Indirect | SsmKind::IndirectStringArray(None)) {
                    return Ok(true);
                }
                let buckets = &s.indices[s.col_index[col] as usize];
                let (entry, first) = buckets.find(row)?;
                let mut file = open_path(&s.data_file)?;
                let mut bytes = Vec::new();
                s.bucket_into(&mut file, buckets.bucket[entry], &mut bytes)?;
                let at = s.col_offset[col] as usize;
                let slot = (row - first) as usize;
                if matches!(kind, SsmKind::Indirect) {
                    let offset = read_u64(&bytes, at + 8 * slot, s.big)?;
                    let desc = &self.columns[index];
                    if !desc.fixed_shape && desc.ndim > 0 {
                        return ssm_has_shape(&s.data_file, s.big, offset);
                    }
                    Ok(offset != 0)
                } else {
                    Ok(read_i32(&bytes, at + 12 * slot + 8, s.big)? > 0)
                }
            }
            Manager::Ism(s) if matches!(s.columns[col], IsmValue::Indirect(_)) => {
                let i = s.rows.partition_point(|&r| r <= row).saturating_sub(1);
                if i + 1 >= s.rows.len() || row < s.rows[i] {
                    return err(format!("row {row} beyond the IncrementalStMan index"));
                }
                let at = BUCKET_START + u64::from(s.buckets[i]) * s.bucket_size as u64;
                let bytes = read_at(&mut open_path(&s.data_file)?, at, s.bucket_size)?;
                let intervals = s.intervals(&bytes, col)?;
                let k = intervals.partition_point(|&(r, _)| r <= row - s.rows[i]);
                if k == 0 {
                    return err(format!("no IncrementalStMan interval for row {row}"));
                }
                Ok(read_u64(&bytes, 4 + intervals[k - 1].1 as usize, s.big)? != 0)
            }
            Manager::Ism(s) => match &s.columns[col] {
                IsmValue::Unsupported(reason) => err(reason.clone()),
                _ => Ok(true),
            },
            Manager::Unsupported(reason) => err(reason.clone()),
        }
    }

    /// Check the array records of rows `start..start+count` of a column of
    /// indirect arrays, without reading values: every shape must be readable,
    /// and with `shape` every row must have an array of it.
    pub(crate) fn check_arrays(
        &self,
        name: &str,
        start: u64,
        count: u64,
        shape: Option<&[i64]>,
    ) -> Result<()> {
        let index = self.column(name)?;
        let (slot, col) = self.binding[index];
        let runs = [(start, count)];
        let (offsets, data_file, big) = match &self.managers[slot].manager {
            Manager::Ssm(s) => {
                let mut file = open_data(&s.data_file)?;
                let offsets = s.array_offsets(&mut file, &mut Default::default(), col, &runs)?;
                (offsets, &s.data_file, s.big)
            }
            Manager::Ism(s) => (s.array_offsets(col, start, count)?, &s.data_file, s.big),
            _ => return err(format!("{name} is not a column of indirect arrays")),
        };
        let mut arrays: Option<IndirectFile> = None;
        let mut last = 0;
        for (row, offset) in offsets {
            if offset == 0 {
                if shape.is_some() {
                    return err(format!("row {row} has no array"));
                }
                continue;
            }
            if offset == last {
                continue; // rows of an IncrementalStMan share an array
            }
            if arrays.is_none() {
                arrays = Some(IndirectFile::open(data_file, big)?);
            }
            let file = arrays.as_mut().unwrap();
            let found = file
                .shape(offset)
                .map_err(|e| MsError(format!("row {row}: {e}")))?;
            last = offset;
            if let Some(shape) = shape
                && found != shape
            {
                return err(format!("row {row} has the shape {found:?}, not {shape:?}"));
            }
        }
        Ok(())
    }

    /// Read rows `start..start+count` of a column; `count` 0 means to the end.
    pub fn read_column(&self, name: &str, start: u64, count: u64) -> Result<ColumnData> {
        self.read_column_slice(name, start, count, None)
    }

    /// Read rows `start..start+count` of a column (`count` 0: to the end),
    /// each cell cut to `slice`: per cell axis (casacore order) the first
    /// pixel and the length; None reads whole cells. The tiled managers read
    /// only the tiles that intersect the slice; the others read whole cells
    /// and cut them.
    pub fn read_column_slice(
        &self,
        name: &str,
        start: u64,
        count: u64,
        slice: Option<&[(i64, i64)]>,
    ) -> Result<ColumnData> {
        let index = self.column(name)?;
        let desc = &self.columns[index];
        let count = if count == 0 {
            self.nrows.saturating_sub(start)
        } else {
            count
        };
        if start + count > self.nrows {
            return err(format!(
                "rows {start}..{} exceed the {} rows of the table",
                start + count,
                self.nrows
            ));
        }
        let (slot, col) = self.binding[index];
        let manager = &self.managers[slot];
        let cut = |d: ColumnData| match slice {
            Some(s) if d.nrows > 0 => cut_cells(d, s),
            _ => Ok(d),
        };
        let mut data = match &manager.manager {
            Manager::Ssm(ssm) => ssm.read(desc, col, start, count).and_then(cut),
            Manager::Ism(ism) => ism.read(desc, col, start, count).and_then(cut),
            Manager::Tsm(tsm) => tsm.read(desc, col, start..start + count, count, slice),
            Manager::Unsupported(reason) => err(reason.clone()),
        }
        .map_err(|e| MsError(format!("{}: {e}", desc.name)))?;
        if count == 0 {
            data.shape = match slice {
                Some(s) if !desc.shape.is_empty() && s.len() <= desc.shape.len() => {
                    resolve_slice(s, &desc.shape)?
                        .iter()
                        .map(|&(_, n)| n)
                        .collect()
                }
                _ => desc.shape.clone(),
            };
        }
        Ok(data)
    }

    /// Read the rows `rows` (in any order)
    /// of a column, each cell cut to `slice` as `read_column_slice`, in the
    /// order of `rows`. The tiled managers read them in one pass through one
    /// tile cache; the others read each run of consecutive rows.
    pub fn read_rows(
        &self,
        name: &str,
        rows: &[u64],
        slice: Option<&[(i64, i64)]>,
    ) -> Result<ColumnData> {
        let index = self.column(name)?;
        let desc = &self.columns[index];
        if let Some(&bad) = rows.iter().find(|&&r| r >= self.nrows) {
            return err(format!(
                "row {bad} exceeds the {} rows of the table",
                self.nrows
            ));
        }
        if rows.is_empty() {
            return self.read_column_slice(name, 0, 0, slice).map(|mut d| {
                d.nrows = 0;
                d.bytes.clear();
                d.strings.clear();
                d
            });
        }
        let (slot, col) = self.binding[index];
        if let Manager::Tsm(tsm) = &self.managers[slot].manager {
            return tsm
                .read(desc, col, rows.iter().copied(), rows.len() as u64, slice)
                .map_err(|e| MsError(format!("{}: {e}", desc.name)));
        }
        let mut runs = Vec::new();
        let mut at = 0;
        while at < rows.len() {
            let mut n = 1;
            while at + n < rows.len() && rows[at + n] == rows[at] + n as u64 {
                n += 1;
            }
            runs.push((rows[at], n as u64));
            at += n;
        }
        let cut = |d: ColumnData| match slice {
            Some(s) if d.nrows > 0 => cut_cells(d, s),
            _ => Ok(d),
        };
        match &self.managers[slot].manager {
            Manager::Ssm(ssm) => ssm.read_runs(desc, col, &runs).and_then(cut),
            Manager::Ism(ism) => ism.read_runs(desc, col, &runs).and_then(cut),
            Manager::Unsupported(reason) => err(reason.clone()),
            Manager::Tsm(_) => unreachable!("handled above"),
        }
        .map_err(|e| MsError(format!("{}: {e}", desc.name)))
    }

    /// JSON description of the table for the Python layer.
    pub fn describe_json(&self) -> String {
        let mut out = format!(
            "{{\"path\":\"{}\",\"nrows\":{},\"little_endian\":{},\"columns\":[",
            json_escape(&self.path.to_string_lossy()),
            self.nrows,
            self.little_endian
        );
        for (i, c) in self.columns.iter().enumerate() {
            let (slot, col) = self.binding[i];
            let manager = &self.managers[slot];
            let supported = match &manager.manager {
                Manager::Unsupported(_) => false,
                Manager::Ism(ism) => ism.supports(col),
                _ => true,
            };
            if i > 0 {
                out.push(',');
            }
            out.push_str(&format!(
                "{{\"name\":\"{}\",\"dtype\":\"{}\",\"is_array\":{},\"option\":{},\"ndim\":{},\"shape\":[{}],\"max_length\":{},\"manager_type\":\"{}\",\"manager_name\":\"{}\",\"manager_seq\":{},\"supported\":{}}}",
                json_escape(&c.name),
                c.dtype.numpy(),
                c.is_array,
                c.option,
                c.ndim,
                c.shape.iter().map(|s| s.to_string()).collect::<Vec<_>>().join(","),
                c.max_length,
                json_escape(&manager.kind),
                json_escape(&c.manager_name),
                manager.seq,
                supported
            ));
        }
        out.push_str("]}");
        out
    }
}

/// The row count in the sync record of `table.lock`: after the 260-byte
/// request list comes a canonical `uInt` length and an AipsIO `sync` object.
fn lock_sync_rows(dir: &Path) -> Result<Option<u64>> {
    let path = dir.join("table.lock");
    if !path.is_file() {
        return Ok(None);
    }
    let bytes = read_path(&path)?;
    const REQUESTS: usize = (1 + 2 * 32) * 4;
    if bytes.len() < REQUESTS + 4 {
        return Ok(None);
    }
    let length = read_u32(&bytes, REQUESTS, true)? as usize;
    if length == 0 {
        return Ok(None);
    }
    let info = bytes
        .get(REQUESTS + 4..REQUESTS + 4 + length)
        .ok_or_else(|| MsError("truncated table.lock sync record".into()))?;
    let mut c = Cursor::new(info, true);
    c.magic()?;
    let sync = c.start_expect("sync")?;
    let nrows = if sync.version == 1 {
        u64::from(c.u32()?)
    } else {
        c.u64()?
    };
    Ok(Some(nrows))
}

fn json_escape(s: &str) -> String {
    let mut out = String::with_capacity(s.len());
    for ch in s.chars() {
        match ch {
            '"' => out.push_str("\\\""),
            '\\' => out.push_str("\\\\"),
            c if (c as u32) < 0x20 => out.push_str(&format!("\\u{:04x}", c as u32)),
            c => out.push(c),
        }
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    fn object(kind: &str, version: u32, body: &[u8]) -> Vec<u8> {
        let mut out = Vec::new();
        let length = 4 + 4 + kind.len() + 4 + body.len();
        out.extend((length as u32).to_be_bytes());
        out.extend((kind.len() as u32).to_be_bytes());
        out.extend(kind.as_bytes());
        out.extend(version.to_be_bytes());
        out.extend(body);
        out
    }

    /// The error of a read does not depend on the buffer it reuses, which
    /// on several threads is not the one of a single thread (#637).
    #[test]
    fn read_errors_do_not_depend_on_the_buffer() {
        let path = std::env::temp_dir().join(format!("snel-637-{}", std::process::id()));
        std::fs::write(&path, [0u8; 100]).unwrap();
        let mut file = File::open(&path).unwrap();
        let n = READ_GAP_BYTES + 1;
        let end = i64::MAX as u64;
        for offset in [
            0,
            50,
            1 << 40,
            end - n as u64,
            end - 9,
            end,
            end + 1,
            u64::MAX,
        ] {
            let mut empty = Vec::new();
            let a = read_at_into(&mut file, offset, n, &mut empty).unwrap_err();
            let b = read_at_into(&mut file, offset, n, &mut vec![0; n]).unwrap_err();
            assert_eq!(a, b);
            assert_eq!(empty.capacity(), 0);
        }
        drop(file);
        std::fs::remove_file(&path).unwrap();
    }

    #[test]
    fn aipsio_objects_nest_and_skip() {
        let inner = object("Inner", 7, &[1, 2, 3]);
        let mut body = Vec::new();
        body.extend(5u32.to_be_bytes());
        body.extend(inner);
        body.extend(9u32.to_be_bytes());
        let mut bytes = MAGIC.to_be_bytes().to_vec();
        bytes.extend(object("Outer", 2, &body));
        let mut c = Cursor::new(&bytes, true);
        c.magic().unwrap();
        let outer = c.start_expect("Outer").unwrap();
        assert_eq!(outer.version, 2);
        assert_eq!(c.u32().unwrap(), 5);
        c.skip_object().unwrap();
        assert_eq!(c.u32().unwrap(), 9);
        c.end(&outer);
        assert_eq!(c.pos, bytes.len());
    }

    #[test]
    fn iposition_and_block_versions() {
        let mut body = 2u32.to_be_bytes().to_vec();
        body.extend(3i32.to_be_bytes());
        body.extend((-1i32).to_be_bytes());
        let ipos = object("IPosition", 1, &body);
        let mut c = Cursor::new(&ipos, true);
        assert_eq!(c.iposition().unwrap(), vec![3, -1]);
        let mut body = 2u32.to_le_bytes().to_vec();
        body.extend(7u64.to_le_bytes());
        body.extend(8u64.to_le_bytes());
        let mut block = Vec::new();
        let length = 4 + 4 + 5 + 4 + body.len();
        block.extend((length as u32).to_le_bytes());
        block.extend(5u32.to_le_bytes());
        block.extend(b"Block");
        block.extend(1u32.to_le_bytes());
        block.extend(body);
        let mut c = Cursor::new(&block, false);
        assert_eq!(c.block_u64().unwrap(), vec![7, 8]);
    }

    #[test]
    fn bits_are_least_significant_first() {
        let mut out = Vec::new();
        bits_into(&mut out, &[0b0000_0101, 0b1000_0000], 1, 10).unwrap();
        assert_eq!(out, vec![0, 1, 0, 0, 0, 0, 0, 0, 0, 0]);
        let mut out = Vec::new();
        bits_into(&mut out, &[0b0000_0101, 0b1000_0000], 0, 16).unwrap();
        assert_eq!(out[15], 1);
        assert!(bits_into(&mut out, &[0], 0, 9).is_err());
    }

    #[test]
    fn read_at_into_reuses_and_refuses_short_reads() {
        let path = std::env::temp_dir().join(format!("snel-read-at-{}.tmp", std::process::id()));
        let bytes: Vec<u8> = (0..=255u8).cycle().take(1000).collect();
        std::fs::write(&path, &bytes).unwrap();
        let mut file = File::open(&path).unwrap();
        // Shrinking, equal and growing lengths into one buffer: each read
        // holds exactly the file's bytes, as `read_at` returns them.
        let mut buf = vec![7u8; 300];
        for (at, n) in [(10u64, 200usize), (500, 200), (0, 1000), (999, 1), (3, 0)] {
            read_at_into(&mut file, at, n, &mut buf).unwrap();
            assert_eq!(buf, &bytes[at as usize..at as usize + n]);
            assert_eq!(read_at(&mut file, at, n).unwrap(), buf);
        }
        // A short read fails with the message `read_at` gave before #439
        // (`vec![0; n]` and `read_exact`), into a fresh or a reused buffer.
        let want = "read of 200 bytes at 900 failed: failed to fill whole buffer";
        assert_eq!(read_at(&mut file, 900, 200).unwrap_err().0, want);
        let mut buf = vec![1u8; 200];
        assert_eq!(
            read_at_into(&mut file, 900, 200, &mut buf).unwrap_err().0,
            want
        );
        drop(file);
        std::fs::remove_file(&path).unwrap();
    }

    #[test]
    fn read_pieces_scatter_the_span_and_refuse_short_reads() {
        let path =
            std::env::temp_dir().join(format!("snel-read-pieces-{}.tmp", std::process::id()));
        let bytes: Vec<u8> = (0..=255u8).cycle().take(1000).collect();
        std::fs::write(&path, &bytes).unwrap();
        let mut file = File::open(&path).unwrap();
        let mut scratch = Vec::new();
        // Gaps before, between and after the pieces, adjacent pieces, and
        // a scratch buffer reused across reads (shorter and longer gaps).
        let cases: [&[(usize, usize, usize)]; 4] = [
            &[(0, 0, 10)],
            &[(5, 3, 7), (20, 10, 4), (24, 14, 6), (300, 40, 100)],
            &[(1, 0, 1), (3, 1, 1), (900, 2, 50)],
            &[],
        ];
        for at in [0u64, 17] {
            for pieces in cases {
                let mut out = vec![0xaau8; 160];
                read_pieces(&mut file, at, pieces, &mut out, &mut scratch).unwrap();
                let mut want = vec![0xaau8; 160];
                for &(src, dst, n) in pieces {
                    let s = at as usize + src;
                    want[dst..dst + n].copy_from_slice(&bytes[s..s + n]);
                }
                assert_eq!(out, want, "at {at}, pieces {pieces:?}");
            }
        }
        // More targets than one vectored read takes (IOV_MAX is 1,024 on
        // Linux): 3,000 one-byte pieces with one-byte gaps, so the read
        // continues over several calls.
        let many: Vec<(usize, usize, usize)> = (0..3000).map(|i| (2 * i + 1, i, 1)).collect();
        let big: Vec<u8> = (0..7000u32).map(|i| (i * 7 % 251) as u8).collect();
        let big_path = path.with_extension("big");
        std::fs::write(&big_path, &big).unwrap();
        let mut big_file = File::open(&big_path).unwrap();
        let mut out = vec![0u8; 3000];
        read_pieces(&mut big_file, 5, &many, &mut out, &mut scratch).unwrap();
        let want: Vec<u8> = (0..3000).map(|i| big[5 + 2 * i + 1]).collect();
        assert_eq!(out, want);
        drop(big_file);
        std::fs::remove_file(&big_path).unwrap();
        // Past the end of the file: the message of `read_at`.
        let mut out = vec![0u8; 160];
        let e = read_pieces(
            &mut file,
            900,
            &[(0, 0, 10), (90, 10, 20)],
            &mut out,
            &mut scratch,
        );
        assert_eq!(
            e.unwrap_err().0,
            "read of 110 bytes at 900 failed: failed to fill whole buffer"
        );
        // Pieces out of order are refused, not read.
        let e = read_pieces(
            &mut file,
            0,
            &[(10, 20, 5), (0, 30, 5)],
            &mut out,
            &mut scratch,
        );
        assert!(e.is_err());
        let e = read_pieces(
            &mut file,
            0,
            &[(0, 20, 5), (10, 0, 5)],
            &mut out,
            &mut scratch,
        );
        assert!(e.is_err());
        drop(file);
        std::fs::remove_file(&path).unwrap();
    }

    #[test]
    fn scatter_share_and_the_per_tile_choice() {
        // #529: unset, 0 and unknown values keep the span read.
        for v in [
            None,
            Some("0"),
            Some("yes"),
            Some("auto:"),
            Some("auto:2"),
            Some("auto:-1"),
        ] {
            assert_eq!(scatter_share(v), None, "{v:?}");
            assert!(!read_directly(scatter_share(v), 1, 100));
        }
        assert_eq!(scatter_share(Some("1")), Some(f64::INFINITY));
        assert_eq!(scatter_share(Some("auto")), Some(0.5));
        assert_eq!(scatter_share(Some("auto:0.25")), Some(0.25));
        assert_eq!(scatter_share(Some("auto:1")), Some(1.0));
        // `1` reads every tile directly, whole cells included.
        assert!(read_directly(Some(f64::INFINITY), 100, 100));
        // `auto`: a quarter of the channels directly, whole cells not.
        assert!(read_directly(Some(0.5), 25, 100));
        assert!(read_directly(Some(0.5), 50, 100));
        assert!(!read_directly(Some(0.5), 51, 100));
        assert!(!read_directly(Some(0.5), 100, 100));
        assert!(!read_directly(Some(0.25), 26, 100));
    }

    #[test]
    fn direct_pieces_equal_the_span_read() {
        // #462: the `SNEL_READ_SCATTER=1` path gives the same bytes and the
        // same errors as the default span read, on every platform.
        let path =
            std::env::temp_dir().join(format!("snel-read-direct-{}.tmp", std::process::id()));
        let bytes: Vec<u8> = (0..7000u32).map(|i| (i * 7 % 251) as u8).collect();
        std::fs::write(&path, &bytes).unwrap();
        let mut file = File::open(&path).unwrap();
        let mut scratch = Vec::new();
        let many: Vec<(usize, usize, usize)> = (0..3000).map(|i| (2 * i + 1, i, 1)).collect();
        // Adjacent in the file and in the output (one run), adjacent in
        // one only (two reads), gaps, and many one-byte pieces.
        let joined: Vec<(usize, usize, usize)> = (0..500).map(|i| (3 * i, 3 * i, 3)).collect();
        let cases: [&[(usize, usize, usize)]; 7] = [
            &[(0, 0, 10)],
            &[(5, 3, 7), (20, 10, 4), (24, 14, 6), (300, 40, 100)],
            &[(1, 0, 1), (3, 1, 1), (900, 2, 50)],
            &[(10, 0, 5), (15, 5, 5), (20, 20, 5), (26, 25, 5)],
            &[],
            &many,
            &joined,
        ];
        for at in [0u64, 17] {
            for pieces in cases {
                let mut want = vec![0xaau8; 3000];
                read_pieces(&mut file, at, pieces, &mut want, &mut scratch).unwrap();
                let mut out = vec![0xaau8; 3000];
                let span =
                    pieces.last().map_or(0, |l| l.0 + l.2) - pieces.first().map_or(0, |f| f.0);
                read_pieces_direct(&file, at, pieces, &mut out, span).unwrap();
                assert_eq!(out, want, "at {at}, {} pieces", pieces.len());
            }
        }
        // Past the end of the file: the span read's message.
        let mut out = vec![0u8; 160];
        let pieces = [(0, 0, 10), (90, 10, 20)];
        let want = read_pieces(&mut file, 6900, &pieces, &mut out, &mut scratch).unwrap_err();
        let got = read_pieces_direct(&file, 6900, &pieces, &mut out, 110).unwrap_err();
        assert_eq!(got.0, want.0);
        assert_eq!(
            got.0,
            "read of 110 bytes at 6900 failed: failed to fill whole buffer"
        );
        // Out of order and overrunning pieces are refused.
        for pieces in [
            &[(10, 20, 5), (0, 30, 5)][..],
            &[(0, 20, 5), (10, 0, 5)],
            &[(0, 158, 5)],
        ] {
            assert!(read_pieces_direct(&file, 0, pieces, &mut out, 20).is_err());
        }
        drop(file);
        std::fs::remove_file(&path).unwrap();
    }

    #[test]
    fn bool_pixels_decode_as_bits_into() {
        let tile = [0b1010_0110u8, 0b0101_1001, 0xff, 0x00];
        for src in 0..20 {
            for count in 0..(32 - src).min(13) {
                let mut want = Vec::new();
                bits_into(&mut want, &tile, src, count).unwrap();
                let mut out = vec![9u8; count + 3];
                copy_pixels(&mut out, 2, &tile, src, count, DataType::Bool, false).unwrap();
                assert_eq!(&out[2..2 + count], &want[..]);
                assert_eq!((out[0], out[1], out[count + 2]), (9, 9, 9));
            }
        }
        let mut out = vec![0u8; 8];
        assert!(copy_pixels(&mut out, 0, &tile, 30, 3, DataType::Bool, false).is_err());
        assert!(copy_pixels(&mut out, 6, &tile, 0, 3, DataType::Bool, false).is_err());
    }

    #[test]
    fn unpack_bits_equals_the_bit_loop() {
        // Every byte value at every bit offset, lengths that end inside a
        // byte, on one and across several bytes (#461).
        let src: Vec<u8> = (0..=255u8).chain((0..=255u8).rev()).collect();
        for bit0 in 0..24 {
            for count in [
                0usize,
                1,
                3,
                7,
                8,
                9,
                15,
                16,
                17,
                63,
                255,
                1000,
                4000 - bit0,
            ] {
                let mut want = Vec::new();
                bits_into(&mut want, &src, bit0, count).unwrap();
                let mut out = vec![9u8; count];
                unpack_bits(&mut out, &src, bit0).unwrap();
                assert_eq!(out, want, "bit0 {bit0}, count {count}");
            }
        }
        let mut out = vec![0u8; 9];
        assert!(unpack_bits(&mut out, &[0xff], 0).is_err());
        assert!(unpack_bits(&mut out[..8], &[0xff], 1).is_err());
        unpack_bits(&mut out[..8], &[0xff], 0).unwrap();
    }

    #[test]
    fn unpack_pieces_read_the_span_and_refuse_short_reads() {
        let path =
            std::env::temp_dir().join(format!("snel-unpack-pieces-{}.tmp", std::process::id()));
        let bytes: Vec<u8> = (0..1000u32).map(|i| (i * 37 % 256) as u8).collect();
        std::fs::write(&path, &bytes).unwrap();
        let mut file = File::open(&path).unwrap();
        let mut scratch = vec![0x55u8; 3];
        let cases: [&[(usize, usize, usize)]; 4] = [
            &[(0, 0, 13)],
            &[(5, 3, 7), (20, 10, 4), (24, 14, 6), (300, 40, 100)],
            &[(1, 0, 1), (3, 1, 1), (900, 2, 50)],
            &[],
        ];
        for at in [0u64, 17] {
            for pieces in cases {
                let mut out = vec![0xaau8; 160];
                unpack_pieces(&mut file, at, pieces, &mut out, &mut scratch).unwrap();
                let mut want = vec![0xaau8; 160];
                for &(src, dst, n) in pieces {
                    let mut bits = Vec::new();
                    bits_into(&mut bits, &bytes[at as usize..], src, n).unwrap();
                    want[dst..dst + n].copy_from_slice(&bits);
                }
                assert_eq!(out, want, "at {at}, pieces {pieces:?}");
            }
        }
        let mut out = vec![0u8; 160];
        let e = unpack_pieces(
            &mut file,
            990,
            &[(0, 0, 10), (90, 10, 20)],
            &mut out,
            &mut scratch,
        );
        assert_eq!(
            e.unwrap_err().0,
            "read of 14 bytes at 990 failed: failed to fill whole buffer"
        );
        let e = unpack_pieces(
            &mut file,
            0,
            &[(10, 20, 5), (0, 30, 5)],
            &mut out,
            &mut scratch,
        );
        assert!(e.is_err());
        drop(file);
        std::fs::remove_file(&path).unwrap();
    }

    #[test]
    fn big_endian_values_are_swapped_per_unit() {
        let mut out = Vec::new();
        convert_into(
            &mut out,
            &[0, 0, 0, 1, 0, 0, 0, 2],
            DataType::Complex,
            1,
            true,
        )
        .unwrap();
        assert_eq!(out, vec![1, 0, 0, 0, 2, 0, 0, 0]);
        let mut out = Vec::new();
        convert_into(&mut out, &[1, 0, 0, 0], DataType::Int, 1, false).unwrap();
        assert_eq!(out, vec![1, 0, 0, 0]);
    }

    #[test]
    fn ssm_index_lookup() {
        let index = SsmIndex {
            last_row: vec![31, 63, 95],
            bucket: vec![4, 5, 6],
        };
        assert_eq!(index.find(0).unwrap(), (0, 0));
        assert_eq!(index.find(31).unwrap(), (0, 0));
        assert_eq!(index.find(32).unwrap(), (1, 32));
        assert_eq!(index.find(95).unwrap(), (2, 64));
        assert!(index.find(96).is_err());
    }

    #[test]
    fn json_description_escapes_names() {
        assert_eq!(json_escape("a\"b\\c\n"), "a\\\"b\\\\c\\u000a");
    }

    /// Smoke test on a real table when `SNEL_MS_FIXTURE` names one; the
    /// column-exact check is `examples/check_ms_reader.py`.
    #[test]
    fn reads_a_fixture_when_given() {
        let Ok(path) = crate::legacy::var("SNEL_MS_FIXTURE") else {
            return;
        };
        let table = Table::open(&path).unwrap();
        assert!(table.nrows > 0);
        for name in ["TIME", "ANTENNA1", "FLAG_ROW", "UVW", "DATA", "FLAG"] {
            let data = table.read_column(name, 0, 0).unwrap();
            assert_eq!(data.nrows, table.nrows, "{name}");
            let cell = if data.shape.is_empty() {
                1
            } else {
                product(&data.shape)
            };
            let dtype = data.dtype.unwrap();
            assert_eq!(
                data.bytes.len(),
                table.nrows as usize * cell * dtype.native_size(),
                "{name}"
            );
        }
        let one = table.read_column("TIME", 2, 1).unwrap();
        let all = table.read_column("TIME", 0, 0).unwrap();
        assert_eq!(one.bytes, all.bytes[16..24]);
        let antenna = Table::open(Path::new(&path).join("ANTENNA")).unwrap();
        let names = antenna.read_column("NAME", 0, 0).unwrap();
        assert_eq!(names.strings.len(), antenna.nrows as usize);
        assert!(names.strings.iter().all(|n| !n.is_empty()));
    }
}
