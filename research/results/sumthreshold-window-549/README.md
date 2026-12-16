# Issue #549: `sum_threshold` window semantics when `average_freq` exceeds a frequency window

## Root cause

In `core/src/sumthreshold.rs` (`sum_threshold_flagger_with_mag`), `windows_freq`
counts pre-averaged input channels and is converted to averaged frequency bins
using Tricolour 0.2.1's integer truncation rule:

```rust
let mut windows_freq: Vec<i64> = p
    .windows_freq
    .iter()
    .map(|&w| ((w as f32).ceil() / factor as f32) as i64)
    .collect();
```

Whenever any entry `w < average_freq` (for example, setting `average_freq: 2` or
`4` in a strategy YAML without overriding the default `windows_freq: [1, 2, 4, 8]`),
integer truncation produced `window == 0`. That `0` passed the upper-bound filter
`w <= a_freq as i64`, reached `sum_threshold_axis0` (`1.0 / 0.0f64 == +inf`), and
panicked in `convolve_flags` at `cum[(window + i - 1) * cols + j]` (`0usize - 1`
underflowing to `usize::MAX`).

## Upstream oracle semantics (AOFlagger 3.5.0 and Tricolour 0.2.1)

1. **AOFlagger 3.5.0** (`algorithms/thresholdconfig.cpp`,
   `algorithms/sumthreshold.cpp`, `lua/telescopestrategies.lua`;
   `research/a-flag-aoflagger.md`):
   - `SumThreshold` has no internal `average_freq` parameter; its window lengths
     $L \in \{1, 2, 4, 8, 16, 32, 64, 128, 256\}$ count cells of the 2-D plane
     passed to it ($L \ge 1$, skipped when $L > N$, with threshold
     $\chi_L = \chi_1 / \rho^{\log_2 L}$ undefined at $L \le 0$).
   - When an AOFlagger Lua strategy averages in frequency first
     (`aoflagger.downsample(data, 1, factor, true)`), `sumthreshold` runs on the
     downsampled plane with $L = 1, 2, 4, \dots$ **downsampled bins** (minimum
     window $L = 1$ bin $= \text{factor}$ native channels; sub-bin windows do
     not exist).
2. **Tricolour 0.2.1 / `katsdpsigproc` `twodflag.py`**:
   - `windows_freq` counts pre-averaged input channels (`default: [1, 2, 4, 8]`)
     alongside `average_freq` (`default: 1`), and scales via
     `np.unique(np.ceil(windows_freq).astype(np.float32) / self.average_freq).astype(np.int64)`.
   - When `w < average_freq`, `window == 0` is **not** clamped to `1` in
     Tricolour: `_sum_threshold1d` computes `rolling_scale = np.float32(1.0 / window)`
     and fails at runtime with `ZeroDivisionError`.

## Design decision: `config check` refuses; Rust kernel drops sub-bin windows without panicking

- **`rang-core config check` and `core_flag.encode_steps` refuse (`ValueError`)**
  any `sum_threshold` step with `average_freq < 1` (or non-integer/bool),
  `windows_time < 1`, `windows_freq < 1`, or `windows_freq < average_freq`
  (where `int(float32(ceil(w)) / float32(average_freq)) < 1`).
  - Silently clamping `0 -> 1` in strategy validation would hide an authoring bug
    (writing `average_freq: 4` while inheriting default `windows_freq: [1, 2, 4, 8]`
    would collapse `[1, 2, 4]` onto bin width `1`, running `[1, 2]` instead of a
    4-scale `[1, 2, 4, 8]` series `windows_freq: [4, 8, 16, 32]`) and would
    silently accept a YAML that crashes upstream Tricolour 0.2.1 with
    `ZeroDivisionError`.
  - Refusing in `core_flag.encode_steps` causes `rang-core config check` (with or
    without `--ms`, via `core_pipeline.strategy_problems`), stage preflight, and
    `core_flag.flag_rows` to fail immediately before reading or writing any data,
    naming the step, the offending `windows_freq` entry, and `average_freq`.
- **Rust kernel defence-in-depth (`core/src/sumthreshold.rs`):**
  - Direct Rust callers of `sum_threshold_flagger` and `sum_threshold` must never
    panic on any `SumThresholdParams`. `sum_threshold_flagger_with_mag` now
    filters `(1..=ntime as i64).contains(&w)` and `(1..=a_freq as i64).contains(&w)`
    (dropping non-positive / sub-bin windows `< 1` at the same gate that already
    drops windows `> ntime` or `> a_freq`), `sum_threshold_axis0` skips
    `window < 1 || window as usize > plen`, and `convolve_flags` returns early
    on `window == 0` or empty dimensions.
- **Byte-identity:** Every shipped strategy (`tricolour:default`, CARACal's
  strategies) and every valid strategy (`min(windows_freq) >= average_freq >= 1`,
  `min(windows_time) >= 1`) executes the exact same operations and produces
  byte-identical flags.

## Verification

- Rust unit test `average_freq_above_frequency_window_drops_sub_bin_windows_without_underflow`
  in `core/src/sumthreshold.rs`.
- Python unit and CLI tests in `tests/test_sumthreshold_window_549.py` covering
  `core_flag.encode_steps`, `core_pipeline.strategy_problems`,
  `rang-core config check`, and byte-identity of `tricolour:default` and valid
  `average_freq > 1` strategies.
