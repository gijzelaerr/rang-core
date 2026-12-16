# Issue #179 (causes C and D): `sum_threshold` 16-lane tiling, fused `convolve_flags`, `Scratch` pools, and `background_2d` final-filter skip

## Root causes

Following issue #544 (causes A and B: hoisted visibility magnitudes `|V|` and `uvcontsub_flagger` DFT twiddles) and issue #549 (window bounds), four remaining bottlenecks in `core/src/sumthreshold.rs` accounted for redundant memory passes, heap allocations, and register spills during `sum_threshold_flagger`:

1. **Wide tile widths missed `box_filter_axis0_fixed::<1..=16>` (cause D — tiling):**
   `box_filter_axis0_with` dispatches `cols <= 16` to `box_filter_axis0_fixed::<W>`, which keeps the `f64` running sums `[f64; W]` in registers with constant loop bounds and no remainder loop. However, `box_gaussian_filter` tiled axis 0 with `STEP = 256` and axis 1 (and `sum_threshold` axis 1) with `LANE_GROUP = 64`, so every full tile bypassed `box_filter_axis0_fixed` for `box_filter_axis0_lanes` (`s: &mut [f64]` in memory) and inflated transposed `sum_threshold` slabs (`64 * nchan * 8` bytes).
2. **Materialised `avg` and two `u32` prefix-sum convolutions per window (cause C — `convolve_flags`):**
   For each window `w`, `sum_threshold_axis0` wrote `cum: Vec<f64>`, materialised `avg: Vec<f64>` (`n_avg * cols`), and called `convolve_flags` twice (`+rolling_scale` and `-rolling_scale`), allocating two `(n_avg + 2*w - 1) * cols` `u32` prefix arrays (7 memory passes per window). Because a threshold hit at window start `i in 0..n_avg` sets `out_flags[i .. i + w]` (`w` consecutive rows), both `convolve_flags` passes reduce to per-column `u32` countdowns (`rem_pos`, `rem_neg`) evaluated in a single forward pass directly from `cum[(i + w) * cols + j] - cum[i * cols + j]`.
3. **Unconditional post-loop 2-D Gaussian filter in `background_2d` (cause D — redundant final filter):**
   `background_2d` runs `while extend_factor > 0` down to `extend_factor == 1` (where `sigma = [1.0 * spike_width[0], 1.0 * spike_width[1]] == spike_width`), overwrote `background` in place with `|data - background|`, and then unconditionally re-ran `masked_gaussian_filter(..., spike_width, ...)` (16 full 2-D boxcar sweeps) after the loop even when the `extend_factor == 1` pass added zero new flags.
4. **Per-baseline, per-iteration heap allocations (cause C — scratch buffers):**
   Only the four box-filter buffers lived in `Scratch`. Every major iteration of every baseline allocated fresh vectors in `average_freq_mag`, `time_median`, `background_2d`, `median_abs`, `median_abs_axis0`, `sum_threshold`, `sum_threshold_axis0`, `combine_flags`, and `unaverage_freq` (~100+ `Vec` allocations per baseline per major iteration).

## Changes

- **`LANE_GROUP = 16` and `STEP = 16` (`core/src/sumthreshold.rs`):** Every tile of `box_gaussian_filter` along both axes has width `1..=16` and executes `box_filter_axis0_fixed::<1..=16>` in registers; `sum_threshold` axis-1 transposes 16 rows at a time.
- **Fused streaming `sum_threshold_axis0_into` (`core/src/sumthreshold.rs`):** Retains the `f64` prefix sum `cum` (zero rounding drift relative to `cum[i + w] - cum[i]`) and fuses `avg`, `convolve_flags(+rolling_scale)`, and `convolve_flags(-rolling_scale)` into one forward pass using `rem_pos` / `rem_neg` countdown buffers, cutting per-window memory passes from 7 to 2 and eliminating `avg` and both `u32` prefix arrays.
- **`background_2d_into` unchanged-flags skip (`core/src/sumthreshold.rs`):** Collects unflagged `|data - background|` directly into `scratch.bg_med_vals` without clobbering `background`, tracks whether any unflagged cell transitions to flagged during `extend_factor == 1`, and skips the post-loop `masked_gaussian_filter` whenever `iterations >= 1` and `extend_factor == 1` added no new flags.
- **Full per-worker `Scratch` pool (`core/src/sumthreshold.rs`):** Pools all 29 recurring buffers (`BoxScratch`, `StScratch`, `StAxisScratch`, averaging, spectral median, 2-D background, `combine_flags`, and `unaverage_freq`) inside `for_each_init(Scratch::default, ...)`, so steady-state baselines make zero heap allocations after baseline 0 on each worker.

## Byte-identity and verification

- Every floating-point operation, operand type, and association is preserved identically; flags and intermediate `background_2d` values (`f32::to_bits()`) are bit-for-bit identical to the pre-#544 / pre-#179 unfused, unskipped, unpooled reference.
- Unit tests in `core/src/sumthreshold.rs`:
  - `fused_sum_threshold_equals_unfused_convolve_reference`
  - `background_2d_skip_final_filter_matches_unskipped_reference_bit_for_bit` (verifies both `skipped == true` and `skipped == false` branches bit-for-bit)
  - `scratch_pool_stabilises_after_first_baseline_and_matches_reference` (verifies zero `Scratch` capacity growth after baseline 0 and bit-identity against `sum_threshold_flagger_reference`)
- Output-hash gate (`tools/output_hash_gate.py`) passes unchanged across all 8 stages. Host wall-time cut benchmark delegated to the coordinator on the shared host lock.
