// SPDX-License-Identifier: MIT
//! A process-wide cap on the threads of the calibration kernels (issue
//! #456).
//!
//! Copyright (C) 2026 Gijs Molenaar. Licensed under the MIT License;
//! see `LICENSES/MIT.txt`.
//!
//! The global rayon pool is built once, at its first use, with
//! `RAYON_NUM_THREADS` threads, and cannot shrink. While calibrate runs a
//! block of its terms in a child process (issue #82), the parent caps its
//! own kernels with `set_threads(n)`: every kernel run through `install`
//! (the extension's calibration bindings, and `cal::apply` with `threads`
//! 0) then runs in a pool of `n` threads; `set_threads(0)` lifts the cap.
//! The kernels give the same bytes at any thread count, so the cap changes
//! no result.

use std::sync::{Arc, Mutex, MutexGuard};

static CAPPED: Mutex<Option<Arc<rayon::ThreadPool>>> = Mutex::new(None);

fn slot() -> MutexGuard<'static, Option<Arc<rayon::ThreadPool>>> {
    CAPPED.lock().unwrap_or_else(|e| e.into_inner())
}

/// Cap the kernels run through `install` at `threads` threads (0: no cap,
/// the global pool). A kernel already running keeps the pool it started in.
pub fn set_threads(threads: usize) -> Result<(), String> {
    let mut slot = slot();
    if threads == 0 {
        *slot = None;
        return Ok(());
    }
    if slot
        .as_ref()
        .is_some_and(|p| p.current_num_threads() == threads)
    {
        return Ok(());
    }
    let pool = rayon::ThreadPoolBuilder::new()
        .num_threads(threads)
        .thread_name(|i| format!("rang-capped-{i}"))
        .build()
        .map_err(|e| e.to_string())?;
    *slot = Some(Arc::new(pool));
    Ok(())
}

/// The cap's threads (0 when there is none).
pub fn capped_threads() -> usize {
    slot().as_ref().map_or(0, |p| p.current_num_threads())
}

/// The threads a kernel run through `install` here would use: the cap's,
/// else the global pool's.
pub fn threads() -> usize {
    match capped_threads() {
        0 => rayon::current_num_threads(),
        n => n,
    }
}

/// `f` in the capped pool when there is a cap (on one of its threads, the
/// caller waiting), else here.
pub fn install<R: Send>(f: impl FnOnce() -> R + Send) -> R {
    let pool = slot().clone();
    match pool {
        Some(pool) => pool.install(f),
        None => f(),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use rayon::prelude::*;

    // One test only: the cap is process-wide.
    #[test]
    fn cap_sets_and_lifts() {
        set_threads(2).unwrap();
        assert_eq!(capped_threads(), 2);
        assert_eq!(install(rayon::current_num_threads), 2);
        let sum: u64 = install(|| (0..1000u64).into_par_iter().sum());
        assert_eq!(sum, 499_500);
        set_threads(3).unwrap();
        assert_eq!(threads(), 3);
        set_threads(0).unwrap();
        assert_eq!(capped_threads(), 0);
        assert_eq!(threads(), rayon::current_num_threads());
    }
}
