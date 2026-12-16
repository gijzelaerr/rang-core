# Issue #186 follow-up: `antenna_outliers` parallel cache-tiled speedup and unflagged-`NaN` rule

## Root causes

1. **Single-threaded strided memory access (`06cf033d`):**
   - `core/src/antenna_outliers.rs` ran serially on one thread across all cross baselines, channels, and antennas, calling `libm::hypot(f64, f64)` on every dump even when `im == 0.0` (`core_flag` polarised-intensity windows).
   - Steps 1–2 looped `c` outside `t`, striding by `nchan` across `window.re`, `window.im`, and `flags` on every dump, and stored `r[b, c]` baseline-major so Steps 3 and 4 strided by `nchan * 8` bytes across all baselines per channel.
   - Fix (`06cf033d`, byte-identical): 32-channel L1/L2 tiling for sequential row reads, exact `f64::from(re.abs())` when `im == 0.0 && !re.is_nan()`, Rayon parallelism over cross baselines, cache-tiled `[ncross, nchan] -> [nchan, ncross]` transpose, and Rayon parallelism over channels, antennas, and output baselines.
2. **Unflagged `NaN` samples entering `col` (commit 2):**
   - When an unflagged cell had `re.is_nan() || im.is_nan()`, `hypot(re, im)` pushed `+NaN` into `col`, where `f64::total_cmp` sorted `+NaN` above `+inf` (neither skipping `NaN` like `sum_threshold`'s `average_freq` and `uvcontsub_flagger`, nor propagating `NaN` like `np.median`).
   - Reachability: custom strategies only (running `antenna_outliers` before `flag_nans_zeros` or after `unflag`, or direct Rust calls); all shipped strategies run `flag_nans_zeros` first and are byte-identical.
   - Fix (commit 2): guard `!fl_t[k] && !re_t[k].is_nan() && !im_t[k].is_nan()` so unflagged `NaN` samples are treated as missing, matching `average_freq` and `uvcontsub_flagger`.
