# Issue #569: Rayon in-place `cal_model_divided` kernel

## Root cause

When `calibrate.casa_phase_weights: true` is active (`calmode='p'` `G` and
`Gpol` solves), `rang.cal_gain._Field.prepare` calls `rang.cal_gain.model_divided`
on every prepared visibility block. After `#517` capped temporaries at
`ROW_BLOCK_CELLS = 1 << 14`, `model_divided` looped in pure Python over slices
of `step = max(1, ROW_BLOCK_CELLS // nchan)` rows (`4` rows per iteration on
4,096-channel MeerKAT data) and dispatched 14 strided NumPy array allocations
and ufunc calls per parallel hand (`0` and `3`) on a single thread.

## Fix

- `core/src/cal/model_divided.rs` (`rang_core::cal::model_divided::model_divided`,
  exposed as `rang._core.cal_model_divided` in `core/py/src/cal_gain.rs`):
  divides parallel hands `0` and `3` of `ncell` four-correlation cells in place
  over 16,384-cell Rayon blocks (with runtime `avx2` dispatch on x86-64 without
  FMA contraction, as `#552`), reproducing NumPy's `CDOUBLE_divide` (Smith's
  `f64` formula, cast back to `f32`), `model = 1 + 0i`, and
  `weights *= (|M|^2 as f32)` where unflagged and `|M|^2 > 0` in `f64`, and
  setting `weights = +0.0`, `flag = 1` elsewhere while leaving cross hands
  (`1` and `2`) and untouched cells bit-exact.
- `python/rang/cal_gain.py` (`model_divided`): allocates the four C-contiguous
  output copies as before (keeping caller inputs untouched and `base is None`)
  and invokes `rang._core.cal_model_divided` in one GIL-released call when
  `shape[-1] == 4`.

## Verification

- `cargo test --release --manifest-path core/Cargo.toml --lib cal::model_divided`:
  3 passed (`SSE2` vs `AVX2` and Rayon thread counts `1, 2, 3, 4, 8`).
- `pytest tests/test_model_divided_569.py tests/test_cal_hot_517.py tests/test_a3_casa_phase_weights.py tests/test_cal_gain.py tests/test_calib_prepack.py tests/test_c2e_calibrate.py tests/test_spdx_headers.py tests/test_w4_2_boundaries.py`:
  99 passed (`tobytes()` identity across all `38,025` non-NaN-datum IEEE-754
  special 4-tuples over `±0.0`, subnormals, `±1e-30`, finite, `±3e38`, `±inf`,
  flagged/zero-weight mixes, Fortran/negative-stride/broadcast layouts,
  subprocesses pinned to `RAYON_NUM_THREADS` in `{1, 2, 3, 4, 8}`, and
  end-to-end `gaincal(..., calmode="p", casa_phase_weights=True)` solves).
- `tools/output_hash_gate.py`: PASS (`30.3 s` on `glacier`, reference `079b840a`,
  all 8 stages byte-identical).

## Small-cut timing (Antigravity, exclusive hold on `glacier`, 16 logical CPUs, median of 7 runs)

| Cut `(nrow, nchan, ncorr)` | Cells | Threads | `main` (`a888860b`) `model_divided` | `#569` `model_divided` (incl. 4 output copies) | In-place `cal_model_divided` kernel |
| --- | ---: | ---: | ---: | ---: | ---: |
| `(4032, 1024, 4)` | `4,128,768` | `16` | `283.85 ms` | `58.47 ms` (`4.85x`) | `15.36 ms` (`18.5x`) |
| `(2016, 4096, 4)` | `8,257,536` | `16` | `555.97 ms` | `112.64 ms` (`4.94x`) | `31.05 ms` (`17.9x`) |
| `(4032, 1024, 4)` | `4,128,768` | `1` | `292.38 ms` | `89.39 ms` (`3.27x`) | `48.58 ms` (`6.0x`) |
| `(2016, 4096, 4)` | `8,257,536` | `1` | `560.83 ms` | `183.74 ms` (`3.05x`) | `97.27 ms` (`5.8x`) |
