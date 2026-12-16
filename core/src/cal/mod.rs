// SPDX-License-Identifier: MIT
//! The calibration chain of rang-core (`research/c1-calibration-chain.md`
//! section 4): one module per concern. `apply` corrects and corrupts chunks
//! by calibration terms (task C4a, `research/c4a-apply.md`); `ffi_apply` is
//! its C ABI. `diag` solves the diagonal gain terms (`diag_complex`,
//! `phase`) and `reference` holds CASA's rules around a solve
//! (`minblperant`, `minsnr`, the reference antenna) (task C2a,
//! `research/c2a-gain.md`). `delay` solves the delay term K (QuartiCal's
//! `delay` with its FFT initial estimate; task C2b, `research/c2b-delay.md`).
//! `delay_offset` solves K as QuartiCal's `delay_and_offset` and `bandpass`
//! holds CASA's `fillgaps` for B (task C2c, `research/c2c-bandpass.md`).
//! `parang` rotates by the parallactic angle P, `crosshand` solves KCROSS
//! and Xf, and `leakage` solves Df (task C6, `research/c6-polterms.md`).
//! `diag_stream` runs `diag`'s solve over its cells in blocks, for solution
//! intervals too large to hold (issue #34, `research/selfcal-memory.md`).
//! `diag_dd` solves the direction-dependent `diag_complex` term, one gain
//! per facet direction (task DD1, `research/dd1-facet-gains.md`).
//! `average` holds the weighted sums of the time pre-averaging
//! (`research/run-speed.md` H2). `model_divided` divides the parallel hands
//! by the model in place (`calibrate.casa_phase_weights`, issue #569).

pub mod apply;
pub mod average;
pub mod bandpass;
pub mod crosshand;
pub mod delay;
pub mod delay_offset;
pub mod diag;
pub mod diag_dd;
pub mod diag_stream;
pub mod ffi_apply;
pub mod fluxscale;
pub mod leakage;
pub mod model_divided;
pub mod parang;
pub mod reference;
