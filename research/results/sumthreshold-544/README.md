# sumthreshold-544: hoist window magnitudes `|V|` and `uvcontsub` twiddles in `sumthreshold.rs`

Branch `sumthreshold-544`, 2026-12-16, host glacier. Issue #544, from the
Wave 5 audit (`outputs/agent-mail/from-antigravity.md`, 2026-12-16T10:43,
item 2, causes A and B). An engineering change that must not alter results:
validated by Rust bit-identity tests against the unhoisted reference paths and
by the gain-hash and output-hash gates (`tools/check_all.py --quick`), with
host timing left to the coordinator on the shared lock. Causes C and D and
issue #179 are left untouched for separate commits/branches.

## Root causes confirmed in the code (`main` 01c4cadb)

1. **Cause A: `|V| = re.hypot(im)` recomputed on every major iteration and
   every `Step::SumThreshold` pass (`core/src/sumthreshold.rs`).**
   `sum_threshold_flagger` called `average_freq(re, im, iter_b, ntime, nchan,
   factor)` inside `for _ in 0..p.num_major_iterations`, evaluating
   `re[idx].hypot(im[idx])` (non-vectorizable libm `hypotf`) on every cell —
   already-flagged cells included — even though `window.re` and `window.im` are
   read-only across all major iterations and across every `Step::SumThreshold`
   in `apply_strategies` (e.g. `firstpass_UHF.yaml` runs 4 `sum_threshold`
   steps x 3 `num_major_iterations` = 12 major iterations on the same
   `Window`, and `rang_core_flag_rows` in `core/src/ffi_flag.rs` packs
   polarised intensity into `window.re` with `window.im = 0.0` on every
   populated cell). When `factor == 1` (`average_freq: 1`, the default of
   every shipped strategy), `average_freq` also allocated a `weight` buffer
   and divided every unflagged cell by `1.0f32`.
2. **Cause B: `uvcontsub_flagger` DFT twiddles recomputed on every `(baseline,
   cycle)` (`core/src/sumthreshold.rs`).** Under the default
   `transform_precision: float64` (`numpy_transform == false`),
   `uvcontsub_cycle` called `lowpass_fit`, which allocated and evaluated
   `nchan` `(cos, sin)` twiddle pairs on every baseline and major cycle
   (e.g. `2,016` baselines x `(7 + 10)` cycles = `34,272` times per scan in
   L-band `firstpass`, `1.4e8` `sin`/`cos` calls) for the same `nchan`.

## The change

- **Cause A (`window_magnitudes`, `average_freq_mag`,
  `sum_threshold_flagger_with_mag`, `apply_strategies`):** `window_magnitudes`
  computes `|V|` once per `Window` in parallel across the Rayon pool (and
  lazily once across all `Step::SumThreshold` steps in `apply_strategies`).
  Where `im == 0.0 && !re.is_nan()` (`rang_core_flag_rows`'s packed polarised
  intensity), `re.abs()` produces the exact IEEE-754 bits of `re.hypot(0.0)`
  without calling libm `hypotf`; all other cells call `re.hypot(im)`. When
  `factor == 1`, `average_freq_mag` copies unflagged non-NaN magnitudes
  directly without the `weight` buffer or division by `1.0f32` (`(0.0f32 +
  v) / 1.0f32 == v` bit for bit for every `v >= +0.0f32`).
- **Cause B (`lowpass_twiddles`, `lowpass_fit_with_twiddles`,
  `UvContSubFit`):** `uvcontsub_flagger_with` builds `lowpass_twiddles(nchan)`
  once before the parallel baseline loop (when `!numpy_transform &&
  major_cycles > 0`) and shares the read-only slice across all baselines and
  cycles.

Nothing alters the floating-point operation order of any reduction, median,
filter, or threshold comparison, so every stage and final flag byte is
identical.

## Bit-identity and verification

- `core/src/sumthreshold.rs` (`mod tests`), keeping the pre-#544
  `average_freq`, `lowpass_fit`, `sum_threshold_flagger_reference`, and
  `uvcontsub_flagger_reference` under `#[cfg(test)]`:
  - `window_magnitudes_matches_hypot_bit_for_bit`: checks `.to_bits()` equality
    against `f32::hypot` over `+-0.0`, subnormals, normals, `+-MAX`,
    `+-INFINITY`, quiet NaN payloads, and random pairs with `im = +-0.0` and
    general `im`.
  - `hoisted_magnitudes_and_twiddles_equal_reference_across_windows_and_settings`:
    compares `sum_threshold_flagger`, `uvcontsub_flagger_with` (`float64` and
    `complex64`), and multi-step `apply_strategies` (every intermediate stage
    snapshot and final flags) against the unhoisted reference across four
    window shapes, both `im = 0` polarised-intensity and complex layouts, NaN
    and fully-flagged-baseline edge cases, `average_freq` in `{1, 2, 4, 7}`,
    `num_major_iterations` in `{0, 1, 4}`, and `input_flags_missing` in
    `{false, true}`.
- Local sandbox check (`tools/prepush_check.py`; `root-fmt`, `core-fmt`,
  `ext-fmt`, `ruff`, `ruff-format`, `diff-check`, `root-build`, `root-test`,
  `root-clippy`, `core-build`, `core-test` including all `sumthreshold` tests,
  `core-clippy`, `ext-build`, `ext-clippy`, `pytest`, and `output_hash_gate.py`
  PASS across all 8 stages with unchanged references). `gain_hash_gate.py`
  (archived WSL inputs outside the sandbox) and host timing are left to the
  coordinator's full merge check on the shared lock.
