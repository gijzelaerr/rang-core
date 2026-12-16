# Issue #552: Runtime AVX2 dispatch for wheel-SSE2 kernels

Status, 2026-12-16: **implemented and verified byte-identical locally; wheel timing deferred to coordinator host.**

## Root cause

Local developer builds compile with `.cargo/config.toml`'s `rustflags = ["-C", "target-cpu=x86-64-v3"]`, whereas
distributable x86-64 wheels (`.github/workflows/wheels.yml`, `tools/wheel/build.sh`, `tools/wheel/build.py`) override
`RUSTFLAGS="-C target-cpu=x86-64"` (SSE2 baseline) so wheels run on every x86-64 CPU without `SIGILL`. While
`wgridder`, `gemclean::kernels` and `cal::leakage` already had runtime `is_x86_feature_detected!` dispatch, six hot
kernel families compiled strictly as SSE2 in wheels:

1. `core/src/cal/apply.rs`: `run` per-row 64-channel tile passes (`B`, `K`, `KCross`, `G`, `T`, `Df`, `Xf`, `DfLls`),
   `binned_mats` 2x2 matrix inversion, `PreparedJones::apply_row`, and `apply_jones` per-row loop.
2. `core/src/cal/diag.rs`: `accumulate_cells`, `accumulate_cells_par`, and `accumulate_by_antenna` per-antenna sweeps.
3. `core/src/cal/delay_offset.rs`: `accumulate_blocked` Phase-1 cell-term chunks and Phase-2 per-antenna `elem_add`
   sweeps, plus `accumulate_serial`.
4. `core/src/cal/crosshand.rs`: `kcross_sums` and `xf_sums` 64-channel block accumulations.
5. `core/src/gemclean/multiscale.rs`: `peak`, `peak_masked`, `ordered_dot`, `integrate`, `sub_max`, and
   `subtract_and_max` (`f64` and `f32` `twice` kernels).
6. `core/src/ms_write.rs`: `to_order` endian byte-swapping (`TiledStMan` and `StManArrayFile` writes/reads) and
   `put_bits` / `bool_to_bits_from_zero` boolean bit-packing (`FLAG` and boolean columns).

## Fix and byte-identity design

- **Crate baseline preserved (`x86-64` / SSE2):** `tools/wheel/build.py`'s `baseline_cpu()` stays `"x86-64"` (and now
  strips any leading `v` from `MATURIN_VERSION` as set in CI workflows). Non-AVX2 x86-64 CPUs never execute AVX2
  instructions.
- **No FMA contraction:** Every `#[target_feature(enable = "avx2")]` wrapper enables `"avx2"` only (never `"fma"`), and
  no `mul_add` or FMA intrinsic appears in any of the six modules. Separate IEEE-754 `*` and `+`/`-` operations and
  fixed loop/reduction orders round identically in SSE2 and AVX2.
- **Explicit 256-bit integer SIMD in `ms_write.rs`:**
  - `to_order_avx2` byte-swaps 32 bytes per `_mm256_shuffle_epi8` instruction for 2-, 4- (`Float`, `Int`, `Complex`)
    and 8-byte (`Double`, `DComplex`) elements directly into the output buffer without an intermediate `to_vec()` copy.
  - `put_bits_avx2` and `bool_to_bits_from_zero_avx2` pack 32 one-byte booleans (`non-zero -> 1`, `0 -> 0`, LSB-first)
    into 4 bytes per iteration via `_mm256_cmpeq_epi8` + `!(_mm256_movemask_epi8(...) as u32)`, delegating unaligned
    leading bits and `< 32`-byte tails to the scalar/SWAR path.
- **Receipt reporting (`rang._core.simd_dispatch()`):**
  - Before `#552`:
    ```python
    {
        "levels": {"wgridder": "avx512", "gemclean": "avx512", "leakage": "avx512"},
        "features": ["sse4.2", "avx", "avx2", "fma", "avx512f", "avx512vl", "avx512bw", "avx512dq"],
    }
    ```
  - After `#552`:
    ```python
    {
        "levels": {
            "wgridder": "avx512",
            "gemclean": "avx512",
            "leakage": "avx512",
            "cal_apply": "avx2",
            "cal_diag": "avx2",
            "cal_delay_offset": "avx2",
            "cal_crosshand": "avx2",
            "multiscale": "avx2",
            "ms_write": "avx2",
        },
        "features": ["sse4.2", "avx", "avx2", "fma", "avx512f", "avx512vl", "avx512bw", "avx512dq"],
    }
    ```

## Verification

- Static check across all six modules confirmed zero occurrences of `mul_add`, `fmadd`/`fmsub`/`fnmadd`/`fnmsub`, or
  `target_feature(enable = "...fma...")`.
- Direct bit-comparison unit tests (`sse2_and_avx2_give_identical_bits` in all six modules) run both `*_scalar` and
  `*_avx2` entry points on identical inputs and compare every output float (`to_bits()`) and byte, verified both under
  default `x86-64-v3` and under explicit `RUSTFLAGS="-C target-cpu=x86-64"` (true SSE2 codegen for `*_scalar` vs AVX2
  codegen for `*_avx2`).
- `cargo test --release --lib`, `clippy --all-targets -- -D warnings`, `pytest`, `tools/prepush_check.py` and the
  8-stage `tools/output_hash_gate.py` all pass byte-identically.
