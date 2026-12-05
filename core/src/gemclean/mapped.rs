// SPDX-License-Identifier: MIT
//! A read-only view of a range of a temporary file through the operating
//! system's page cache (research/iquv-mem2.md, issue #32): values written
//! once and then only read, such as a beam's spectrum, are read where the
//! cache holds them, without a copy on the heap. The bytes are the file's,
//! so the values have the bits they were written with. The view is unmapped
//! when dropped; the cache keeps or drops the pages as the host's memory
//! allows, as it does for every other temporary of `-reorder`.
//!
//! Copyright (C) 2026 Gijs Molenaar. Licensed under the MIT License;
//! see `LICENSES/MIT.txt`.
//!
//! Linux and macOS use `mmap`, Windows `MapViewOfFile`; elsewhere (and on
//! 32-bit targets) [`View::map`] returns `None` and the caller reads the
//! range into a vector.

use std::fs::File;

/// Offsets of mapped ranges are multiples of this: the allocation
/// granularity of Windows, and a multiple of every page size in use.
pub const ALIGN: u64 = 1 << 16;

/// A mapped range of a file.
pub struct View {
    ptr: *const u8,
    len: usize,
    #[cfg(windows)]
    mapping: *mut std::ffi::c_void,
}

// SAFETY: the view is read-only memory owned by this value until it is
// dropped; reading it from several threads is as reading a shared slice.
unsafe impl Send for View {}
// SAFETY: as above.
unsafe impl Sync for View {}

impl View {
    /// The mapped bytes.
    pub fn bytes(&self) -> &[u8] {
        // SAFETY: `ptr` is the start of a live read-only mapping of `len`
        // bytes, which lives as long as `self`.
        unsafe { std::slice::from_raw_parts(self.ptr, self.len) }
    }

    /// Map `len` bytes of `file` at `offset` (a multiple of [`ALIGN`]),
    /// which the file must already hold. `None` when the platform has no
    /// mapping here or the call fails: the caller then reads the range.
    pub fn map(file: &File, offset: u64, len: usize) -> Option<View> {
        if len == 0 || !offset.is_multiple_of(ALIGN) {
            return None;
        }
        imp::map(file, offset, len)
    }
}

impl Drop for View {
    fn drop(&mut self) {
        imp::unmap(self);
    }
}

#[cfg(all(unix, target_pointer_width = "64"))]
mod imp {
    use super::View;
    use std::ffi::c_void;
    use std::fs::File;
    use std::os::fd::AsRawFd;

    const PROT_READ: i32 = 1;
    const MAP_SHARED: i32 = 1;
    /// Linux: fill the page table at the call, from the cache, in one go.
    #[cfg(target_os = "linux")]
    const MAP_POPULATE: i32 = 0x8000;
    #[cfg(not(target_os = "linux"))]
    const MAP_POPULATE: i32 = 0;

    unsafe extern "C" {
        fn mmap(
            addr: *mut c_void,
            len: usize,
            prot: i32,
            flags: i32,
            fd: i32,
            off: i64,
        ) -> *mut c_void;
        fn munmap(addr: *mut c_void, len: usize) -> i32;
    }

    pub fn map(file: &File, offset: u64, len: usize) -> Option<View> {
        let off = i64::try_from(offset).ok()?;
        // SAFETY: a new read-only shared mapping of an open file, at an
        // address the kernel picks; nothing else refers to it.
        let p = unsafe {
            mmap(
                std::ptr::null_mut(),
                len,
                PROT_READ,
                MAP_SHARED | MAP_POPULATE,
                file.as_raw_fd(),
                off,
            )
        };
        if p as isize == -1 || p.is_null() {
            return None;
        }
        Some(View {
            ptr: p.cast::<u8>(),
            len,
        })
    }

    pub fn unmap(v: &mut View) {
        // SAFETY: the mapping made by `map`, unmapped once.
        unsafe {
            munmap(v.ptr.cast_mut().cast::<c_void>(), v.len);
        }
    }
}

#[cfg(all(windows, target_pointer_width = "64"))]
mod imp {
    use super::View;
    use std::ffi::c_void;
    use std::fs::File;
    use std::os::windows::io::AsRawHandle;

    const PAGE_READONLY: u32 = 0x02;
    const FILE_MAP_READ: u32 = 0x04;

    #[link(name = "kernel32")]
    unsafe extern "system" {
        fn CreateFileMappingW(
            file: *mut c_void,
            attributes: *mut c_void,
            protect: u32,
            max_high: u32,
            max_low: u32,
            name: *const u16,
        ) -> *mut c_void;
        fn MapViewOfFile(
            mapping: *mut c_void,
            access: u32,
            offset_high: u32,
            offset_low: u32,
            bytes: usize,
        ) -> *mut c_void;
        fn UnmapViewOfFile(base: *const c_void) -> i32;
        fn CloseHandle(handle: *mut c_void) -> i32;
    }

    pub fn map(file: &File, offset: u64, len: usize) -> Option<View> {
        // SAFETY: a read-only section over the open file at its present
        // size, and a view of `len` bytes of it; both are released in
        // `unmap` (or here, when the view fails).
        unsafe {
            let mapping = CreateFileMappingW(
                file.as_raw_handle().cast::<c_void>(),
                std::ptr::null_mut(),
                PAGE_READONLY,
                0,
                0,
                std::ptr::null(),
            );
            if mapping.is_null() {
                return None;
            }
            let p = MapViewOfFile(
                mapping,
                FILE_MAP_READ,
                (offset >> 32) as u32,
                offset as u32,
                len,
            );
            if p.is_null() {
                CloseHandle(mapping);
                return None;
            }
            Some(View {
                ptr: p.cast::<u8>(),
                len,
                mapping,
            })
        }
    }

    pub fn unmap(v: &mut View) {
        // SAFETY: the view and section made by `map`, released once.
        unsafe {
            UnmapViewOfFile(v.ptr.cast::<c_void>());
            CloseHandle(v.mapping);
        }
    }
}

#[cfg(not(any(
    all(unix, target_pointer_width = "64"),
    all(windows, target_pointer_width = "64")
)))]
mod imp {
    use super::View;
    use std::fs::File;

    pub fn map(_file: &File, _offset: u64, _len: usize) -> Option<View> {
        None
    }

    pub fn unmap(_v: &mut View) {}
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::io::Write;

    #[test]
    fn a_view_holds_the_file_bytes_and_lets_go_of_the_file() {
        let path =
            std::env::temp_dir().join(format!("rang-mapped-test-{}.tmp", std::process::id()));
        let mut f = std::fs::OpenOptions::new()
            .read(true)
            .write(true)
            .create(true)
            .truncate(true)
            .open(&path)
            .unwrap();
        let bytes: Vec<u8> = (0..3 * ALIGN as usize + 777)
            .map(|i| (i * 31 % 251) as u8)
            .collect();
        f.write_all(&bytes).unwrap();
        assert!(
            View::map(&f, 5, 10).is_none(),
            "an unaligned offset is refused"
        );
        if let Some(v) = View::map(&f, ALIGN, 2 * ALIGN as usize + 700) {
            assert_eq!(v.bytes(), &bytes[ALIGN as usize..3 * ALIGN as usize + 700]);
            // The file grows while a view is open; a later view sees the new bytes.
            f.write_all(&[7u8; 100_000]).unwrap();
            let w = View::map(&f, 3 * ALIGN, 70_000).unwrap();
            assert_eq!(w.bytes()[..777], bytes[3 * ALIGN as usize..]);
            assert!(w.bytes()[777..].iter().all(|&b| b == 7));
            assert_eq!(v.bytes()[0], bytes[ALIGN as usize]);
        } else {
            assert!(
                !cfg!(any(target_os = "linux", windows)),
                "this platform maps"
            );
        }
        drop(f);
        std::fs::remove_file(&path).unwrap();
        assert!(!path.exists());
    }
}
