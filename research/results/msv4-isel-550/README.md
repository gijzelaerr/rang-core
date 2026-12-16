# Issue #550: MSv4 `RowSource.getcol_rows` `isel` slicing and `run_flag`/`_write_flags` array path

## Root causes

1. `RowSource.getcol_rows` (`python/rang/msv4.py`) called
   `part.ds[var].isel(time=slice(t0, t1)).values`, decoding and allocating every
   `baseline_id` and every `frequency` channel in `[t0, t1)` from Zarr before
   indexing `bi` and `chans` in NumPy. Under baseline-chunked `msv4.flag`
   (`max_rows`, `B` baseline blocks) or channel-sliced `calibrate`/`image`
   reads, every block decompressed all baselines and all channels of the
   partition (`B`-fold read amplification).
2. `run_flag` and `_write_flags` (`python/rang/msv4.py`) accumulated a Python
   `dict` `{int(row): flag_2d}` with one entry per row (`~3.63M` Python `int`
   keys and 2-D NumPy views on a full scan), sorted the keys, re-stacked rows
   with `[new[int(r)] for r in here]` per time chunk, and ran two additional
   per-row Python loops for `flag_sha256` and `flagged_cells`.

## Fix

1. `RowSource.getcol_rows` now computes an $O(\text{nrows} + \text{nbaseline})$
   presence mask over `[b0, b1)`:
   - when all baselines in `[b0, b1)` are requested, passes
     `baseline_id=slice(b0, b1)` (`BasicIndexer`);
   - when a sparse/non-contiguous subset is requested (for example when a
     store's `baseline_id` order differs from `(ANTENNA1, ANTENNA2)` or on small
     row subsets), passes the sorted unique `baseline_id` indices;
   - when `chans is not None` and `"frequency" in array.dims`, passes
     `frequency=chans` directly in `array.isel(...)` before `.values`.
2. `run_flag` pre-allocates one contiguous `(len(rows), nchan, ncorr)` `bool`
   buffer aligned with the already-sorted `rows = np.flatnonzero(keep)` and
   places each worker block via `np.searchsorted(rows, r)` with no duplicate
   concatenation peak and no per-row `dict`.
3. `_write_flags` writes time chunks directly by indexing `flags[sel]`, computes
   `flagged_cells` via `int(flags.sum(dtype=np.int64))`, and computes
   `flag_sha256` via `hashlib.sha256(flags.tobytes()).hexdigest()` (keeping
   backward compatibility when `new` is a `dict` or an unsorted `(rows, flags)`
   pair).

## Verification

- Outputs are byte-identical: `tests/test_msv4_isel_550.py` compares
  `RowSource.getcol_rows`, `StoreSource.getcol_rows`, `msv4.run_flag` (with
  `max_rows=2` baseline chunking, `bool` and `uint8` `FLAG`), and `_write_flags`
  against the pre-#550 `time`-only-`isel` and per-row-`dict` implementations on
  `tests/data/msv4/m05.zip`, checking every file byte of the Zarr store, every
  summary field (`flag_sha256`, `flagged_cells`, `time_writes`, `flag_dtype`),
  and verifying with a spy on `xarray.DataArray.isel` that `baseline_id` and
  `frequency` are sliced before `.values`.
