# Issue #564: vectorised baseline indexing and static-mask caching in `core_flag`, and single-pass `solver_flags.flag_pass`

## Root causes

1. **`python/rang/core_flag.py` (`flag_rows`):**
   - `unique_baselines` packed `(antenna1, antenna2)` as `int64` words and ran `np.unique` without `return_inverse=True`; `flag_rows` then built a Python `dict` of `(int(a1), int(a2))` tuples and iterated row-by-row in pure Python over `nrow` (`zip(antenna1, antenna2)`) to build `baseline_index`.
   - Every `flag_rows(..., masks=None)` call re-opened and parsed both shipped `.staticmask` `.npy` files from disk and rebuilt `mask_freqs` and `mask_offsets`.
2. **`python/rang/solver_flags.py` (`flag_pass` and `or_writer`):**
   - `flag_pass` looped over every solution interval `t in range(ntime)`, ran a full linear `np.flatnonzero(tb == t)` scan (`O(ntime * nrow)`), and called `core_chunks.read_rows` + `fld.prepare` separately per interval (issuing `4 * ntime` small MS column reads when `solint: int`), even though `flag_residual_diag` in Rust already accepts per-row `time_bin` indices across all `ntime` intervals.
   - After reading, `flag_pass` invoked `or_writer` once per interval in `pending`, opening, locking, and closing a separate `core_writeback.WriteBack` session for every interval that added a flag instead of writing all added flags in one `WriteBack` session.

## Changes (all byte-identical)

- **`core_flag._unique_baselines_and_index` and `_default_packed_masks`:** Returns `(ubl, baseline_index)` in one vectorised `np.unique(..., return_inverse=True)` call on the same 64-bit `(a1, a2)` words as `unique_baselines`, and caches loaded static masks (keyed by `(resolved_path, mtime_ns, size)`) and default packed `(n_masks, mask_freqs, mask_offsets)`.
- **`solver_flags.flag_pass` and `or_writer`:** Pre-indexes intervals once in `O(nrow log nrow)`, reads `fld.rows` in one sequential sweep of `block_rows` slabs, evaluates `flag_residual_diag` across each slab's `tb[p]` bins, runs `interval_flags` and frees each interval's residual buffer as soon as its last row is read, and writes all `pending` intervals in one `WriteBack` session via `or_writer.many(pending)` (while preserving per-interval callbacks for custom `write` callables such as `cal_selfcal._flag_pass`).
