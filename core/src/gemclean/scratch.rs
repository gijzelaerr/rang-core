// SPDX-License-Identifier: MIT
//! Temporary files for gemclean's `-reorder` (research/gemclean-memory2.md,
//! issue #32): data written once and read back where it is used, as
//! WSClean's reordered visibility files. Values come back with the bits they
//! were written with (little-endian raw bytes), so nothing computed from
//! them changes. A file is removed when its last handle is dropped, also on
//! an error return or a panic that unwinds.
//!
//! Copyright (C) 2026 Gijs Molenaar. Licensed under the MIT License;
//! see `LICENSES/MIT.txt`.

use crate::clean_certified::Complex;
use std::fs::File;
use std::io::{Read, Seek, SeekFrom, Write};
use std::path::{Path, PathBuf};
use std::sync::{Arc, Mutex, OnceLock};

/// Bytes moved per read or write call.
const BLOCK: usize = 1 << 22;

/// Values written and read back as their in-memory bytes
/// ([`TempFile::append_plain`]).
///
/// # Safety
/// Implementors have no padding bytes and no pointers, and every byte
/// pattern of their size is a valid value.
pub unsafe trait Plain: Copy + Send + Sync + 'static {}
unsafe impl Plain for u32 {}
unsafe impl Plain for f32 {}
unsafe impl Plain for f64 {}
unsafe impl Plain for [f64; 3] {}
// `repr(C)` of two `f64`.
unsafe impl Plain for Complex<f64> {}

/// Where a vector of plain values was written: its file, offset and length.
pub struct Home {
    file: Arc<TempFile>,
    offset: u64,
    len: usize,
}

impl Home {
    /// Write `v` to `file`.
    pub fn write<V: Plain>(file: &Arc<TempFile>, v: &[V]) -> Result<Home, String> {
        Ok(Home {
            file: Arc::clone(file),
            offset: file.append_plain(v)?,
            len: v.len(),
        })
    }

    /// The values back, bit for bit.
    pub fn read<V: Plain>(&self) -> Result<Vec<V>, String> {
        self.file.read_plain(self.offset, self.len)
    }

    /// The values' count.
    pub fn len(&self) -> usize {
        self.len
    }

    pub fn is_empty(&self) -> bool {
        self.len == 0
    }
}

/// A vector kept in a temporary file while it is not needed and read back,
/// bit for bit, when it is (research/iquv-mem.md). It is written once, at
/// its first [`Parked::park`]; later parks only free the memory, since the
/// values do not change.
pub struct Parked<V: Plain> {
    data: Vec<V>,
    /// Where the values were written, once they have been.
    home: Option<Home>,
    resident: bool,
}

impl<V: Plain> Parked<V> {
    pub fn new(data: Vec<V>) -> Self {
        Parked {
            data,
            home: None,
            resident: true,
        }
    }

    /// The values; only while resident.
    pub fn get(&self) -> &Vec<V> {
        assert!(
            self.resident,
            "a parked buffer was used before it was read back"
        );
        &self.data
    }

    /// Free the values, writing them to `file` the first time.
    pub fn park(&mut self, file: &Arc<TempFile>) -> Result<(), String> {
        if !self.resident {
            return Ok(());
        }
        if self.home.is_none() {
            self.home = Some(Home::write(file, &self.data)?);
        }
        self.data = Vec::new();
        self.resident = false;
        Ok(())
    }

    /// Whether the values have been written to a file.
    pub fn has_home(&self) -> bool {
        self.home.is_some()
    }

    /// Read the values back if they are parked.
    pub fn restore(&mut self) -> Result<(), String> {
        if !self.resident {
            self.data = self
                .home
                .as_ref()
                .expect("a parked buffer has a home")
                .read()?;
            self.resident = true;
        }
        Ok(())
    }

    pub fn is_resident(&self) -> bool {
        self.resident
    }

    /// Bytes held in memory.
    pub fn held_bytes(&self) -> usize {
        self.data.capacity() * std::mem::size_of::<V>()
    }

    /// Bytes in the file while parked (0 when resident).
    pub fn parked_bytes(&self) -> usize {
        match (&self.home, self.resident) {
            (Some(h), false) => h.len * std::mem::size_of::<V>(),
            _ => 0,
        }
    }
}

/// Plain values of a temporary file, read through the page cache
/// ([`TempFile::view`]).
pub struct Viewed<V: Plain> {
    view: super::mapped::View,
    len: usize,
    values: std::marker::PhantomData<V>,
}

impl<V: Plain> std::ops::Deref for Viewed<V> {
    type Target = [V];

    fn deref(&self) -> &[V] {
        // SAFETY: the view holds `len` values' bytes at an address aligned
        // for `V` (checked in `TempFile::view`), and any bytes make a
        // `Plain` value; the file is append-only, so they do not change.
        unsafe { std::slice::from_raw_parts(self.view.bytes().as_ptr().cast::<V>(), self.len) }
    }
}

/// Plain values while they are read: a borrowed slice, a view of a
/// temporary file, or (where files are not mapped) a copy read from it.
pub enum Kept<'a, V: Plain> {
    Borrowed(&'a [V]),
    Viewed(Viewed<V>),
    Read(Vec<V>),
}

impl<V: Plain> std::ops::Deref for Kept<'_, V> {
    type Target = [V];

    fn deref(&self) -> &[V] {
        match self {
            Kept::Borrowed(s) => s,
            Kept::Viewed(v) => v,
            Kept::Read(v) => v,
        }
    }
}

/// An append-only temporary file, read back at recorded offsets.
pub struct TempFile {
    path: PathBuf,
    file: Mutex<Option<File>>,
    written: Mutex<u64>,
    /// Handles for reads at an offset ([`TempFile::read_at_into`]), opened
    /// when first used, one per thread of the pool up to their number.
    readers: Vec<OnceLock<File>>,
}

/// Handles of [`TempFile::read_at_into`]: threads beyond share them.
const READERS: usize = 64;

/// Fill `buf` from `file` at `offset`, without the file's cursor.
#[cfg(unix)]
fn read_exact_at(file: &File, buf: &mut [u8], offset: u64) -> std::io::Result<()> {
    std::os::unix::fs::FileExt::read_exact_at(file, buf, offset)
}

/// Fill `buf` from `file` at `offset`. The handle's cursor moves, which
/// nothing reads: these handles are read only here.
#[cfg(windows)]
fn read_exact_at(file: &File, mut buf: &mut [u8], mut offset: u64) -> std::io::Result<()> {
    use std::os::windows::fs::FileExt;
    while !buf.is_empty() {
        match file.seek_read(buf, offset) {
            Ok(0) => return Err(std::io::ErrorKind::UnexpectedEof.into()),
            Ok(n) => {
                buf = &mut buf[n..];
                offset += n as u64;
            }
            Err(e) if e.kind() == std::io::ErrorKind::Interrupted => {}
            Err(e) => return Err(e),
        }
    }
    Ok(())
}

impl TempFile {
    /// Create (truncate) `path`.
    pub fn create(path: PathBuf) -> Result<TempFile, String> {
        let file = std::fs::OpenOptions::new()
            .read(true)
            .write(true)
            .create(true)
            .truncate(true)
            .open(&path)
            .map_err(|e| format!("{}: {e}", path.display()))?;
        Ok(TempFile {
            path,
            file: Mutex::new(Some(file)),
            written: Mutex::new(0),
            readers: (0..READERS).map(|_| OnceLock::new()).collect(),
        })
    }

    pub fn path(&self) -> &Path {
        &self.path
    }

    /// Bytes written so far.
    pub fn len(&self) -> u64 {
        *self.written.lock().expect("no panic while writing")
    }

    pub fn is_empty(&self) -> bool {
        self.len() == 0
    }

    fn err(&self, e: std::io::Error) -> String {
        format!("{}: {e}", self.path.display())
    }

    /// Append `bytes(i)` for every block of `n` values of `size` bytes, and
    /// return the offset of the first.
    fn append_with(
        &self,
        n: usize,
        size: usize,
        mut fill: impl FnMut(usize, usize, &mut Vec<u8>),
    ) -> Result<u64, String> {
        let mut guard = self.file.lock().expect("no panic while writing");
        let file = guard.as_mut().ok_or("the temporary file is closed")?;
        let mut written = self.written.lock().expect("no panic while writing");
        let offset = *written;
        file.seek(SeekFrom::Start(offset))
            .map_err(|e| self.err(e))?;
        let per = (BLOCK / size).max(1);
        let mut buf = Vec::with_capacity(per * size);
        let mut start = 0;
        while start < n {
            let end = (start + per).min(n);
            buf.clear();
            fill(start, end, &mut buf);
            file.write_all(&buf).map_err(|e| self.err(e))?;
            start = end;
        }
        *written = offset + (n * size) as u64;
        Ok(offset)
    }

    /// Read `n` values of `size` bytes at `offset`, block by block.
    fn read_with(
        &self,
        offset: u64,
        n: usize,
        size: usize,
        mut take: impl FnMut(&[u8]),
    ) -> Result<(), String> {
        let mut guard = self.file.lock().expect("no panic while reading");
        let file = guard.as_mut().ok_or("the temporary file is closed")?;
        file.seek(SeekFrom::Start(offset))
            .map_err(|e| self.err(e))?;
        let per = (BLOCK / size).max(1);
        let mut buf = vec![0u8; per * size];
        let mut left = n;
        while left > 0 {
            let k = left.min(per);
            file.read_exact(&mut buf[..k * size])
                .map_err(|e| self.err(e))?;
            take(&buf[..k * size]);
            left -= k;
        }
        Ok(())
    }

    /// Append single-precision complex values; their offset.
    pub fn append_c32(&self, v: &[Complex<f32>]) -> Result<u64, String> {
        self.append_with(v.len(), 8, |a, b, buf| {
            for x in &v[a..b] {
                buf.extend_from_slice(&x.re.to_le_bytes());
                buf.extend_from_slice(&x.im.to_le_bytes());
            }
        })
    }

    /// Read `n` values written by [`TempFile::append_c32`] at `offset`.
    pub fn read_c32(&self, offset: u64, n: usize) -> Result<Vec<Complex<f32>>, String> {
        let mut out = Vec::with_capacity(n);
        self.read_with(offset, n, 8, |b| {
            for c in b.chunks_exact(8) {
                out.push(Complex::new(
                    f32::from_le_bytes(c[..4].try_into().expect("4 bytes")),
                    f32::from_le_bytes(c[4..].try_into().expect("4 bytes")),
                ));
            }
        })?;
        Ok(out)
    }

    /// Append plain values as their in-memory bytes; their offset
    /// (research/iquv-mem.md: a gridder plan parked between major cycles).
    pub fn append_plain<V: Plain>(&self, v: &[V]) -> Result<u64, String> {
        self.append_plain_at(v, 1)
    }

    /// [`TempFile::append_plain`] at the next multiple of
    /// [`super::mapped::ALIGN`] (the gap is left as a hole), so that the
    /// values can be read through [`TempFile::view`].
    pub fn append_plain_aligned<V: Plain>(&self, v: &[V]) -> Result<u64, String> {
        self.append_plain_at(v, super::mapped::ALIGN)
    }

    fn append_plain_at<V: Plain>(&self, v: &[V], align: u64) -> Result<u64, String> {
        // SAFETY: `Plain` values have no padding and no pointers, so all
        // their bytes are initialised.
        let bytes = unsafe {
            std::slice::from_raw_parts(v.as_ptr().cast::<u8>(), std::mem::size_of_val(v))
        };
        let mut guard = self.file.lock().expect("no panic while writing");
        let file = guard.as_mut().ok_or("the temporary file is closed")?;
        let mut written = self.written.lock().expect("no panic while writing");
        let offset = written.next_multiple_of(align);
        file.seek(SeekFrom::Start(offset))
            .map_err(|e| self.err(e))?;
        file.write_all(bytes).map_err(|e| self.err(e))?;
        *written = offset + bytes.len() as u64;
        Ok(offset)
    }

    /// The `n` values written by [`TempFile::append_plain_aligned`] at
    /// `offset`, read where the page cache holds them
    /// (research/iquv-mem2.md); `None` where the platform does not map
    /// files, and then [`TempFile::read_plain`] reads them.
    pub fn view<V: Plain>(&self, offset: u64, n: usize) -> Option<Viewed<V>> {
        let guard = self.file.lock().expect("no panic while reading");
        let file = guard.as_ref()?;
        let view = super::mapped::View::map(file, offset, n * std::mem::size_of::<V>())?;
        // A mapping starts on a page and the offset is a multiple of ALIGN.
        (view.bytes().as_ptr() as usize)
            .is_multiple_of(std::mem::align_of::<V>())
            .then_some(Viewed {
                view,
                len: n,
                values: std::marker::PhantomData,
            })
    }

    /// The `n` values written by [`TempFile::append_plain_aligned`] at
    /// `offset`, for reading: a view where files are mapped, else a copy.
    pub fn kept<V: Plain>(&self, offset: u64, n: usize) -> Result<Kept<'static, V>, String> {
        match self.view(offset, n) {
            Some(v) => Ok(Kept::Viewed(v)),
            None => Ok(Kept::Read(self.read_plain(offset, n)?)),
        }
    }

    /// Fill `out` with the values written at `offset` (their bytes, so
    /// their bits), through a handle of the calling thread's own where the
    /// platform reads at an offset: threads of the pool read side by side,
    /// and nothing is allocated or mapped.
    pub fn read_at_into<V: Plain>(&self, offset: u64, out: &mut [V]) -> Result<(), String> {
        #[cfg(any(unix, windows))]
        {
            let slot = &self.readers[rayon::current_thread_index().unwrap_or(0) % READERS];
            let file = match slot.get() {
                Some(f) => f,
                None => {
                    let f = File::open(&self.path).map_err(|e| self.err(e))?;
                    slot.get_or_init(|| f)
                }
            };
            // SAFETY: the bytes of initialised `Plain` values, written
            // through as bytes; any bytes make a `Plain` value.
            let bytes = unsafe {
                std::slice::from_raw_parts_mut(
                    out.as_mut_ptr().cast::<u8>(),
                    std::mem::size_of_val(out),
                )
            };
            read_exact_at(file, bytes, offset).map_err(|e| self.err(e))
        }
        #[cfg(not(any(unix, windows)))]
        {
            out.copy_from_slice(&self.read_plain(offset, out.len())?);
            Ok(())
        }
    }

    /// Read `n` values written by [`TempFile::append_plain`] at `offset`,
    /// straight into a new vector, with the bits they were written with.
    pub fn read_plain<V: Plain>(&self, offset: u64, n: usize) -> Result<Vec<V>, String> {
        // SAFETY: every byte pattern, zero included, is a `Plain` value.
        let mut out: Vec<V> = vec![unsafe { std::mem::zeroed() }; n];
        // SAFETY: the bytes of initialised `Plain` values, written through
        // as bytes; any bytes make a `Plain` value.
        let bytes = unsafe {
            std::slice::from_raw_parts_mut(
                out.as_mut_ptr().cast::<u8>(),
                std::mem::size_of_val(out.as_slice()),
            )
        };
        let mut guard = self.file.lock().expect("no panic while reading");
        let file = guard.as_mut().ok_or("the temporary file is closed")?;
        file.seek(SeekFrom::Start(offset))
            .map_err(|e| self.err(e))?;
        file.read_exact(bytes).map_err(|e| self.err(e))?;
        Ok(out)
    }

    /// Append `f32` values; their offset.
    pub fn append_f32(&self, v: &[f32]) -> Result<u64, String> {
        self.append_with(v.len(), 4, |a, b, buf| {
            for x in &v[a..b] {
                buf.extend_from_slice(&x.to_le_bytes());
            }
        })
    }

    /// Read `n` values written by [`TempFile::append_f32`] at `offset`.
    pub fn read_f32(&self, offset: u64, n: usize) -> Result<Vec<f32>, String> {
        let mut out = Vec::with_capacity(n);
        self.read_with(offset, n, 4, |b| {
            for c in b.chunks_exact(4) {
                out.push(f32::from_le_bytes(c.try_into().expect("4 bytes")));
            }
        })?;
        Ok(out)
    }
}

impl Drop for TempFile {
    fn drop(&mut self) {
        // Closed before it is removed: Windows does not remove an open file.
        if let Ok(f) = self.file.get_mut() {
            drop(f.take());
        }
        self.readers.clear();
        let _ = std::fs::remove_file(&self.path);
    }
}

/// The path of a temporary file `<dir>/<stem of name>-<what>-<pid>.tmp`:
/// `dir` is `-temp-dir`, else the directory of `-name`.
pub fn temp_path(temp_dir: Option<&Path>, name: &str, what: &str) -> PathBuf {
    let name = Path::new(name);
    let stem = name
        .file_name()
        .map(|s| s.to_string_lossy().into_owned())
        .unwrap_or_else(|| "gemclean".into());
    let dir = match temp_dir {
        Some(d) => d.to_path_buf(),
        None => name
            .parent()
            .filter(|p| !p.as_os_str().is_empty())
            .map(Path::to_path_buf)
            .unwrap_or_else(|| PathBuf::from(".")),
    };
    dir.join(format!("{stem}-{what}-{}.tmp", std::process::id()))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn values_come_back_bit_for_bit_and_the_file_goes() {
        let dir = std::env::temp_dir();
        let path = temp_path(Some(&dir), "scratch-test", "t");
        let f = TempFile::create(path.clone()).unwrap();
        let a: Vec<Complex<f32>> = (0..300_000)
            .map(|i| Complex::new(i as f32 * 1.5e-3, -(i as f32).sqrt()))
            .chain([
                Complex::new(f32::NAN, -0.0),
                Complex::new(f32::MIN_POSITIVE / 2.0, 1e38),
            ])
            .collect();
        let b: Vec<f32> = (0..1_100_000).map(|i| (i as f32).sin()).collect();
        let oa = f.append_c32(&a).unwrap();
        let ob = f.append_f32(&b).unwrap();
        assert_eq!(oa, 0);
        assert_eq!(ob, 8 * a.len() as u64);
        let a2 = f.read_c32(oa, a.len()).unwrap();
        let b2 = f.read_f32(ob, b.len()).unwrap();
        let bits = |v: &[Complex<f32>]| -> Vec<(u32, u32)> {
            v.iter().map(|c| (c.re.to_bits(), c.im.to_bits())).collect()
        };
        assert_eq!(bits(&a), bits(&a2));
        assert!(b.iter().zip(&b2).all(|(x, y)| x.to_bits() == y.to_bits()));
        assert!(path.exists());
        drop(f);
        assert!(!path.exists());
    }

    #[test]
    fn plain_values_and_parked_vectors_come_back_bit_for_bit() {
        let dir = std::env::temp_dir();
        let path = temp_path(Some(&dir), "scratch-plain-test", "t");
        let f = Arc::new(TempFile::create(path.clone()).unwrap());
        let x: Vec<f64> = (0..700_000)
            .map(|i| (i as f64).sqrt() * 1e-3)
            .chain([f64::NAN, -0.0, f64::MIN_POSITIVE / 4.0])
            .collect();
        let c: Vec<[f64; 3]> = (0..1000).map(|i| [i as f64, -(i as f64), 0.5]).collect();
        let ox = f.append_plain(&x).unwrap();
        let oc = f.append_plain(&c).unwrap();
        let x2: Vec<f64> = f.read_plain(ox, x.len()).unwrap();
        let c2: Vec<[f64; 3]> = f.read_plain(oc, c.len()).unwrap();
        assert!(x.iter().zip(&x2).all(|(a, b)| a.to_bits() == b.to_bits()));
        assert_eq!(x.len(), x2.len());
        assert_eq!(c, c2);
        // Aligned values come back through a view (or, where files are not
        // mapped, there is none), also after later appends.
        let z: Vec<Complex<f64>> = (0..200_000)
            .map(|i| Complex::new((i as f64).sin(), -(i as f64).sqrt()))
            .chain([Complex::new(f64::NAN, -0.0)])
            .collect();
        let oz = f.append_plain_aligned(&z).unwrap();
        assert!(oz.is_multiple_of(crate::gemclean::mapped::ALIGN) && oz >= oc + 24_000);
        let bits = |v: &[Complex<f64>]| -> Vec<(u64, u64)> {
            v.iter().map(|c| (c.re.to_bits(), c.im.to_bits())).collect()
        };
        let viewed = f.view::<Complex<f64>>(oz, z.len());
        assert!(viewed.is_some() || !cfg!(any(target_os = "linux", windows)));
        f.append_plain(&x).unwrap();
        if let Some(v) = &viewed {
            assert_eq!(bits(v), bits(&z));
        }
        let z2: Vec<Complex<f64>> = f.read_plain(oz, z.len()).unwrap();
        assert_eq!(bits(&z2), bits(&z));
        drop(viewed);
        let w: Vec<u32> = (0..5000).map(|i| i * 7).collect();
        let mut p = Parked::new(w.clone());
        assert!(!p.has_home());
        p.park(&f).unwrap();
        let after_first = f.len();
        assert_eq!(p.held_bytes(), 0);
        assert_eq!(p.parked_bytes(), 4 * w.len());
        p.restore().unwrap();
        assert_eq!(p.get(), &w);
        p.park(&f).unwrap();
        assert_eq!(f.len(), after_first, "written once");
        p.restore().unwrap();
        assert_eq!(p.get(), &w);
        drop(p);
        drop(f);
        assert!(!path.exists());
    }
}
