# A tile cache sized to the row band (issue #242)

Status: **frozen 2026-12-15, before the change is committed.** Engineering,
byte-identical. Results go in section 4.

## 1. Defect

`core/src/ms.rs` reads a tiled column through a cache of 64 tiles and clears
it whole when it is full. When the read region spans more than 64 tiles per
row band (a channel-split tile shape such as `[4, 32, 8]` on 4,096 channels,
128 tiles a band), every row clears the cache, and each tile is read once per
row it holds instead of once per band: read amplification equal to the tile's
row depth. The sets measured so far have tiles spanning every channel, so the
defect has not been hit.

## 2. Change

- The capacity is the larger of 64 and twice the tiles one row band of the
  read region spans, capped at 512 MiB of tiles.
- When the cache is full, the tiles of other row bands go first; only when
  the current band alone fills it is the cache cleared, as before.
- A process-wide count of tiles read (`rang_core::ms::tile_reads`, and
  `_core.tile_reads()` in Python) makes amplification visible.

Values read are unchanged by construction: the cache only decides whether a
tile is read again.

## 3. Check (rule frozen here)

- **B0:** every existing reader test (`tests/test_sliced_read.py`, including
  the evicting-cache test with 644 tiles a column; the casacure oracle tests;
  `test_large_tables_270.py`) and the full suite pass unchanged, and the
  output-hash gate in CI is unchanged.
- **B1:** a table written by rang's writer, 64 rows × 4,096 channels × 4
  correlations, complex64 DATA with `TiledColumnStMan` tiles `[4, 32, 8]`
  (128 tiles a band, 8 rows a band, 1,024 tiles). A whole-column read and a
  read of channels 100-3,999 equal the written values, and the whole read
  costs exactly 1,024 tile reads (before the change: 8,192, measured on the
  same table with the old code).
- **B2:** the same reads timed before and after (median of 5), reported, not
  gated.

## 4. Results

(after the run)

## Amendment 1 (2026-12-15, after the first B1 run, before any reading of the fix)

B1 as frozen cannot be read. The first run gave 0 cached tile reads before
and after the change. Since #439, `Tsm::read` sends rows in ascending order
(whole columns, ranges, the stages' row lists) through `read_ascending`,
which reads the file spans straight into the output with no tile cache. Only
rows in any other order use the cache this issue is about. The issue's
evidence predates #439, so #242's read amplification does not reach today's
stage reads.

B1' reads the same table with the rows reversed (`getcol_rows`, rows 63 to
0, whole cells and channels 100-3,999): the only path that uses the cache.
Pass: the values equal the written ones, and the whole read costs 1,024 tile
reads with the change. The old code's count is measured on the same table
and reported. B0 and B2 are unchanged. The frozen whole and sliced reads are
still run and reported; they must equal the written values.

## 4. Results (2026-12-15, cloud container)

**Pass under amendment 1.** `results/tile-cache-242/b1-old.json` and
`b1-new.json` (the old count from a build of this branch with the old
capacity and clear-all rule, so that the counter exists in both).

| read | tile reads, old | new | median time, old | new |
| --- | --- | --- | --- | --- |
| whole column (ascending) | 0 | 0 | 2.9 ms | 2.7 ms |
| channels 100-3,999 (ascending) | 0 | 0 | 2.1 ms | 2.3 ms |
| rows reversed, whole cells | 8,192 | **1,024** | 8.2 ms | 4.1 ms |
| rows reversed, channels 100-3,999 | 7,808 | **976** | 7.4 ms | 2.9 ms |

- Every read equals the written values.
- Out of order, each tile is now read once (1,024 tiles; 976 for the 122
  channel tiles the slice touches), against 8× before.
- The times are from page-cached files and only show the direction.
- B0: `test_sliced_read.py`, including the 644-tile evicting-cache test, and
  the full suite pass. A new test, `tests/test_tile_cache_242.py`, keeps the
  once-per-tile count.

**What it changes in practice:** nothing for today's stage reads, which are
ascending and take `read_ascending` (#439). Only out-of-order row lists
(`getcol_rows` with unsorted rows) on tiles that split the channels gain.
#248, which this issue was a prerequisite for, should take #439's path into
account.
