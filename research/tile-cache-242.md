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
