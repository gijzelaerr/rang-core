# `split-speed`: batched `StandardStMan` / `IncrementalStMan` `read_rows` and contiguous/ascending block I/O in `split`

## Root cause

When `rang-core split` (and `rang-core run`'s post-flag `average` step) runs
with `--timebin > 0`, `split.plan` orders the selected rows by
`(scan_bin_start, group, ANTENNA1, ANTENNA2, row)`, which interleaves rows
across integration dumps (non-ascending, length-1 runs). Three file-I/O
bottlenecks dominated wall time:

1. `Table::read_rows` (`core/src/ms.rs`) called
   `self.read_column_slice(name, row, 1, slice)` once per consecutive run of
   rows on `StandardStMan` and `IncrementalStMan`. For `M` non-ascending rows
   this opened the manager's data file `M` times per column (plus a second
   `StringBuckets` file open per run on every `SsmKind::Direct` array column
   such as `UVW`, `WEIGHT`, and `SIGMA` even when `dtype != DataType::Str`),
   re-read and re-parsed the same 32 KiB SSM/ISM buckets repeatedly without a
   bucket cache, and copied tiny one-row `ColumnData` buffers one by one.
2. `split._block` (`python/rang/split.py`) passed the non-ascending `rows`
   vector straight to `t.getcol_rows(col, rows)` for every column, forcing
   `TiledStMan` visibility columns (`DATA`, `FLAG`, `WEIGHT_SPECTRUM`) off
   `read_ascending` onto `read_cached`, and read `INT_COLUMNS` at `rows` first
   only to slice `[row_starts]` when `len(row_starts) == len(rows)`.
3. `split._weights` allocated a redundant 3-D `float64` `.copy()` when
   broadcasting 2-D `WEIGHT` over `(n, nchan, ncorr)`.

## Fix

- `core/src/ms.rs`:
  - Collect `(start, count)` runs once in `Table::read_rows` and dispatch to
    `Ssm::read_runs` and `Ism::read_runs`.
  - `Ssm::read_runs` (`Ssm::visit_runs`): opens `self.data_file` once per call,
    caches up to 64 buckets (`HashMap<u32, Vec<u8>>`), pre-reserves
    `data.bytes` / `data.strings`, and opens `StringBuckets` on
    `SsmKind::Direct` only when `dtype == DataType::Str`.
  - `Ism::read_runs`: opens `self.data_file` once per call, caches up to 64
    `(bucket_bytes, parsed_intervals)` entries, and pre-reserves output storage.
- `python/rang/split.py` (`plan` unchanged):
  - `_block_reader(t, rows)` uses `t.getcol(name, r0, m)` when `rows` is a
    contiguous ascending slab, `t.getcol(name, r0, m)[inv]` when sorted unique
    `rows` forms a contiguous slab, and ascending `t.getcol_rows(name,
    srows)[inv]` when sorted unique `rows` has gaps (keeping `TiledStMan` on
    `read_ascending`).
  - `_block` reuses `read_col` for `INT_COLUMNS` when `len(row_starts) ==
    len(rows)`, else builds `_block_reader(t, rows[row_starts])`.
  - `_weights` returns the read-only `np.broadcast_to(w[:, None, :], shape)`
    view without copying (`average` never mutates `weight`).

## Verification

- `cargo fmt --check`, `cargo clippy --all-targets -- -D warnings` (`core` and
  `core/py`), and `cargo test --manifest-path core/Cargo.toml --lib ms`: 48
  passed, 0 failed.
- `pytest tests/test_split_io_speed.py tests/test_split_363.py tests/test_split_speed_538.py tests/test_core_ms.py tests/test_core_ms_edge.py tests/test_core_ms_strarray.py tests/test_core_ms_removed_cols.py tests/test_spdx_headers.py tests/test_licence_register.py`:
  88 passed, 4 skipped (exact `.tobytes()` equality across little- and
  big-endian multi-bucket SSM and ISM tables for scalars, booleans, strings,
  direct arrays, string arrays, indirect arrays, and channel slices; all
  `_block_reader` dispatch branches; and multi-block `split.split` with and
  without `WEIGHT_SPECTRUM`).
- `tools/output_hash_gate.py`: PASS (`28.6 s` on `glacier`, reference
  `079b840a`).
- Direct binary comparison on the timing cut below (`bench_split.py verify`):
  every output column of `avg-ws.ms`, `avg-nows.ms`, and `copy-target.ms`
  matches `main` (`a888860b`) `.tobytes()` bit-for-bit.

## Small-cut timing (Antigravity, exclusive hold on `glacier`, median of 3 runs after warmup)

Cut: `4,872` rows (`12` dumps x `406` baselines incl. autos, `28` antennas, 4
scans) x `1,024` channels x `4` correlations (`~160 MiB` `DATA`, `~80 MiB`
`WEIGHT_SPECTRUM`), full MS disk read and write:

| Operation | `main` (`a888860b`) | `split-speed` | Speedup |
| --- | ---: | ---: | ---: |
| `Table.getcol_rows` across 17 SSM/ISM columns (`4,872` baseline-major rows) | `4.2145 s` | `0.0092 s` | `458x` |
| `split.split` (`timebin=24.0, chanbin=4`, with `WEIGHT_SPECTRUM`) | `5.3548 s` | `1.1287 s` | `4.74x` |
| `split.split` (`timebin=24.0, chanbin=4`, 2-D `WEIGHT` only) | `5.8068 s` | `1.1051 s` | `5.25x` |
| `split.split` (`field="SIM-TARGET", timebin=0, chanbin=1`, 2 non-adjacent scans) | `0.2911 s` | `0.2858 s` | `1.02x` |
