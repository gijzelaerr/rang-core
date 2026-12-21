// SPDX-License-Identifier: MIT
//! `gemclean`: a reference CLEAN imager for Measurement Sets with WSClean-like
//! flags (`research/gemclean.md`); the source build's front end of
//! [`snelkat_core::gemclean::cli`] (task G8, `research/g8-wheel.md`; the wheel's is
//! the console script over `snel._core.gemclean_main`).
//!
//! Copyright (C) 2026 Gijs Molenaar. Licensed under the MIT License;
//! see `LICENSES/MIT.txt`.

#[cfg(all(target_os = "linux", target_pointer_width = "64"))]
#[global_allocator]
static ALLOCATOR: snelkat_core::gemclean::host::HugePageAlloc =
    snelkat_core::gemclean::host::HugePageAlloc;

#[cfg(not(all(target_os = "linux", target_pointer_width = "64")))]
#[global_allocator]
static ALLOCATOR: snelkat_core::gemclean::host::CountingAlloc =
    snelkat_core::gemclean::host::CountingAlloc;

fn main() {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let code = snelkat_core::gemclean::cli::main(&args);
    if code != 0 {
        std::process::exit(code);
    }
}
