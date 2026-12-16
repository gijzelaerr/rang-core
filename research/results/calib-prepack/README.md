# `calib-prepack`: pre-packed `cal_apply` tables and 2-D `SIGMA` `calwt` scaling in `cal_gain` / `cal_pol`

## Root causes

1. **Per-chunk `cal_apply.pack` in `cal_gain._Field.prepare` and `cal_pol._PolField.prepare` (`python/rang/cal_gain.py:874-922, 1080-1085`, `python/rang/cal_pol.py:611-626`):**
   Every chunk's `prepare()` call invoked `cal_gain._pre_apply` -> `cal_apply.apply`, which re-converted Python column lists (`table.column(...)`) and re-stacked `table.params` (`CPARAM`/`FPARAM`) and `table.flags` (`FLAG`) across every antenna via `cal_apply.pack` on every read block, every channel-sliced chunk (`bandpass`, `_load_averaged_sliced`), and every two-pass streamed trace/solve sweep (`_pre_apply` accounted for `43.7 s` on `dev-cal` in `cal-hot-517`, `research/tool-timings.md:3484`). Within a `_Field` or `_PolField` instance, `(tables, interp, nant, field_id, solved)` are constant across all chunks.
2. **Double 3-D `(row, chan, 4)` allocation and Python 3-D multiply on 2-D `SIGMA` with `calwt` / `solve_calwt` (`python/rang/cal_gain.py:658-669, 1086-1094`, `python/rang/cal_pol.py:627-652`):**
   When `c[sigma_column]` is a per-row 2-D `SIGMA` `(nrow, 4)` and `solve_calwt` (or `Xf` `calwt`) is enabled, `sigma_weights_rows` allocated and filled a 3-D `(nrow, nchan, 4)` `float32` array via `over_channels(w, data.shape)` (`~129 MB` per 8,192-row × 4,096-channel chunk), and `prepare()` immediately allocated a second 3-D `(nrow, nchan, 4)` `float32` array for `weights * f[:, None, :].astype(np.float32)` (`~134M` float32 multiplications per chunk) while also computing the identical per-row `float32` product `per_row = per_row * f.astype(np.float32)`.

## Changes

- **`python/rang/cal_gain.py`:**
  - Added `_pack_pre_apply`, `_apply_packed_terms`, and `_pre_apply_packed`, and cached `_Field._pre_packed` lazily via `_Field._pre_packed_terms()` (with `self._freq_f64` pre-converted once) so `cal_apply.pack` runs at most once for `lower` and once for `upper` per `_Field` across all read blocks, channel slices, and solver passes.
  - Added `_sigma_per_row` so `_Field.prepare` scales 2-D `SIGMA` `per_row` weights by `f.astype(np.float32)` before calling `over_channels(per_row, data.shape)` once (3-D `SIGMA_SPECTRUM` continues to scale `weights * f[:, None, :]`).
- **`python/rang/cal_pol.py`:**
  - Cached `_PolField._pre_packed` via `_PolField._pre_packed_terms()` (with `self._freq_f64`) and switched `_PolField.prepare` to `cal_gain._pre_apply_packed` and `cal_gain._sigma_per_row`, scaling 2-D `SIGMA` `per_row` by `calwt` or `solve_calwt` (`float32`) before calling `cal_gain.over_channels(per_row, data.shape)` once.

## Verification

- `tests/test_calib_prepack.py`: verifies exact `.tobytes()` equality of `_pre_apply_packed`, `_Field.prepare`, `_PolField.prepare`, and multi-chunk `gaincal` / `bandpass` / `xf` solves against the verbatim pre-change paths across whole-band and channel-sliced reads, 2-D `SIGMA` and 3-D `SIGMA_SPECTRUM`, and `calwt` / `solve_calwt`, as well as `cal_apply.pack` and `over_channels` call counts.
- All outputs are byte-identical (`tools/output_hash_gate.py` all 8 stages PASS).
