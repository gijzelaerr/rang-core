# `#566`: cached compact tables, `_weight_scale`, and empty-chunk skip in `applycal`

## Root causes

1. **Per-chunk table conversion, `np.stack`, and repacking in `_correct` (`python/rang/applycal.py:_correct`):**
   - In `#469`'s `dev-cal` breakdown (`research/results/apply-calwt-fast/README.md`),
     `_correct` spent `84.6 s` while the Rust correction kernel took only
     `29.5 s` and `_weight_scale` `2.0 s`: the remaining `~53 s` was Python
     re-converting `CalTable.column(...)` Python lists to NumPy arrays for
     coverage checks and inside `cal_apply.pack` (`192` conversions per 64-antenna
     table per chunk) and re-stacking `table.params` and `table.flags` from
     per-row Python lists on every MS chunk.
   - **Fix:** `ApplyContext` caches a `_CompactTable` per
     `(table_index, spw, table_field)` (`None` when uncovered) and caches the
     immutable `cal_apply.pack` arrays per `(spw, table_fields)` (and per single
     weighted `G`/`T` term), invoking `rang._core.cal_apply` directly via
     `_apply_packed` on chunks after the first.

2. **Per-chunk `B` channel reduction and `G`/`T` repacking in `_weight_scale` (`python/rang/applycal.py:_weight_scale`):**
   - `_weight_scale` re-stacked `table.params` / `table.flags` and re-ran
     per-antenna row selection on every chunk (`1.6 s` of the `2.0 s` on
     `dev-cal`, vs `0.4 s` in the kernel), and `_b_scale` re-interpolated and
     averaged `(nant, ntime, nchan_sol, 2)` on every chunk even when `B` had a
     single time slot per antenna (`solint: inf, combine: scan`).
   - **Why `cal_apply.calwt_scale` is not byte-identical here:**
     - On 1-channel `G`/`T`, `cal_apply.calwt_scale` squares `f64(hypot(re, im))`
       directly without `cal_apply.apply(..., direction="corrupt")`'s
       `(amp * cos(phase), amp * sin(phase))` `complex64` rounding, differing by
       up to **2 `float32` ULPs** and failing `tests/test_apply_calwt_fast.py`
       (`.tobytes()` assertions on lines 73, 170–171) as well as changing
       `dev_bench --expect` MS hashes when `apply.calwt=true`.
     - On `B`, `cal_apply.calwt_scale` sums `f64(amp)^2` and multiplies
       `sp * sq` in `float64` instead of `_b_scale`'s `float32` channel sum and
       `(sqrt(mean_f32))^2` (`5 float32 ULPs`, `3.4e-7` relative).
     - On multi-channel `G`/`T` (`nchan_sol > 1`), `cal_apply.calwt_scale`
       averages over solution channels (`(nrow, 4)`) instead of interpolating
       per MS channel (`(nrow, nchan, 4)`).
   - **Byte-identical fix:** `_CompactTable.b_weight_scale` pre-computes each
     single-slot antenna's exact `float32` `B` weight scale once per run (making
     per-chunk `B` scaling a pure `s_const[a1] * s_const[a2]` lookup with no
     `np.unique(time)` or channel reduction, while keeping pre-sliced
     `(ts, amp, flg)` for multi-slot `B` antennas), and `G`/`T` `_weight_scale`
     reuses `ApplyContext.packed_single_term` via `_apply_packed`, eliminating
     all per-chunk packing while keeping `WEIGHT` and `WEIGHT_SPECTRUM`
     bit-for-bit identical.

3. **Full-MS upfront copy and unselected-chunk I/O in `apply_complex` (`python/rang/applycal.py:apply_complex`):**
   - `apply_complex` called `w.ensure_column(column, init="data")`, copying
     `DATA` into every chunk of a newly added `CORRECTED_DATA` upfront and then
     overwriting every selected chunk a second time.
   - **Fix:** `apply_complex` uses `w.ensure_column(column, init="deferred")`
     (matching `applycal_groups`, issue `#85`) when `input_column != column`:
     when `column` already exists (`not fresh`), chunks with no selected rows
     (`(row_part[start : start + n] < 0).all()`) do zero reads and zero writes;
     when `fresh`, unselected chunks copy `DATA` once (without writing `FLAG`),
     partially-selected chunks fill unselected rows from `DATA` once, and
     fully-selected chunks write corrected visibilities once before
     `w.initialised(column)`.

## Verification

- `tests/test_applycal_566.py`, `tests/test_apply_calwt_fast.py`,
  `tests/test_apply_fresh.py`, `tests/test_apply_overlap.py`,
  `tests/test_applycal_groups.py`, `tests/test_c4b_applycal.py`,
  `tests/test_chunk_tasks.py`, `tests/test_chunk_tasks_1b.py`: all PASS with
  exact byte-identity.
- `python tools/output_hash_gate.py`: all 8 gated stages PASS byte for byte.
