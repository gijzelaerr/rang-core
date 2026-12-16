<!-- SPDX-License-Identifier: MIT -->
# `pipeline-groups-speed`: run-boundary `_groups` and zero-copy `FLAG` SHA-256

## What changed

- `rang.core_pipeline._groups(columns, rows)` now detects contiguous
  `(FIELD_ID, DATA_DESC_ID, SCAN_NUMBER)` runs in one vectorised pass and
  slices `rows` per run (`O(N + R log R)`, falling back to stable
  `np.lexsort((s, d, f))` + boundary cuts when `n_runs > max(4096, N >> 2)`),
  replacing `np.stack` + `np.unique(..., axis=0, return_inverse=True)` +
  `G` linear `rows[inverse == i]` scans (`O(N log N + G * N)`).
- `stage_flag`, `_store_flags` and `_solve_term` now hash C-contiguous
  `FLAG` and `gains` buffers in place via `digest.update(memoryview(...))`
  without `part.tobytes()` copies, and `stage_flag` counts flagged cells via
  `np.count_nonzero` (`row_counts[~sel_chunk]` on partially selected chunks,
  skipping the `selected` mask and unselected scan altogether when all rows
  are selected).

All returned group keys, row-index arrays, SHA-256 digests and stage
summaries are byte-identical.

## Small-cut timing (`glacier`, exclusive `tools/heavy_lock.py run --`, median of 5–7 runs)

| Operation | `main` (`a888860b`) | `pipeline-groups-speed` | Speedup |
| --- | ---: | ---: | ---: |
| `_groups` (`1,440,000` rows, `60` scans, `4` fields; UHF-D scale) | `1067.22 ms` | `8.60 ms` | **`124.16x`** |
| `_groups` (`200,000` rows, `240` scattered groups; `lexsort` path) | `137.91 ms` | `14.24 ms` | **`9.69x`** |
| `stage_flag` post-read `FLAG` SHA-256 + counts (`128 MiB`, all selected) | `135.26 ms` | `56.68 ms` | **`2.39x`** |
| `stage_flag` post-read `FLAG` SHA-256 + counts (`128 MiB`, 50 % selected) | `174.69 ms` | `132.26 ms` | **`1.32x`** |
