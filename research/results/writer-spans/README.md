# Tiled put by cell spans (#442): identity and cut timings

2026-12-10. Engineering change, no science claim (AGENTS.md, Claims): table
files byte-identical to main's, timings on the dev fixtures (cut timings,
not full size). Branch `writer-spans`, code commit cc298943, on main
dfdeffbd (the base arm). Host nash (36 cores, shared, load 6-27 from other
jobs). Each arm ran in its own shared heavy-lock hold (9 slots; 8 GB for
dev-smoke, 10 GB for dev-cal) at `nice -n 19 ionice -c3` with `--threads 8`.
The run root is `nash:~/rang-data/outputs/20261210-writer-spans/`. The
scripts are in this directory and the compact records (`bench.json`, notes,
phase lines, the quick check's log) are in `runs/`.

## What changed (`core/src/ms_write.rs`)

1. **Cell spans.** `TsmW::put` used to call `runs` for every row. That built
   a `Vec` of (tile, pixel, element, count) along axis 0: for FLAG, one entry
   per channel, because a run is at most the tile's correlation extent. Each
   entry then cost a `BTreeMap` lookup of its tile in `pending` (2-3 lookups)
   and a `put_bits` of 4 bits, done bit by bit.
   - A cell's runs are those of the cell at the tile grid's origin, offset by
     the row's tile number and first pixel. `cell_spans` computes that pattern
     once per cell and tile shape and keeps it on the manager across puts.
     The pattern is grouped by tile in first-touch order, and runs contiguous
     in both the tile and the cell are merged.
   - For a 2-d cell whose tile spans the correlations (FLAG, DATA), each tile
     is now one span per row: one tile lookup per row and tile instead of one
     run and lookup per channel. (The fixtures' FLAG tile shape was not read
     out for this note, so no span count per row is given.)
   - `put_cells` makes the cube's file, offset, bucket size, column offset
     and grid only when the row's cube changes. It no longer clones the
     `TsmCube` (with its values record) per row.
2. **The cache order is unchanged.** Per row, the cache's bookkeeping
   (`touch_tiles`, `section_tiles` / `get_tile`) still runs before the row's
   copy, because evictions write `pending` tiles. No tile buffer is held
   across a row. Holding one across rows (the issue's "once per band") is safe
   only in the whole-column path, and the measured gain without it already
   leaves FLAG puts at 5 s of a 500 s stage, so it was not done.
3. **`put_bits`** packs eight booleans per byte with a fold and a multiply,
   instead of a loop over 8 bits. The result is the same for any byte value:
   non-zero means 1. Its other callers (the SSM paths) get it too.

`runs` stays for `read_cell`. New unit tests:
- `put_bits_packs_like_the_bit_loop`: 2,000 random offsets, lengths and byte
  values, non-zero values other than 1 included, against the bit loop.
- `cell_spans_cover_the_runs_of_every_cell`: for seven cube and tile shapes,
  every element of every cell lands on the tile and pixel `runs` gives it.
  The shapes cover a cell that is not a multiple of the tile, a tile narrower
  than the correlations, a tile wider than the cell's first axis, a 3-d cell
  and a cell with no cell axes. The test also checks one span per tile row
  for 2-d cells.

## Identity

| check | result |
| --- | --- |
| `cargo test --lib ms_write` (Windows, glacier) | 14 passed |
| quick check on nash (`check_all.py --quick --no-lock` inside one 8-slot hold, worktree `writer-spans-check`): fmt, ruff, root and core tests (416 passed) and clippy, extension build and clippy, pytest (2,507 passed, 79 skipped), gain-hash gate, output-hash gate | PASS (`runs/check-quick.log`). Two earlier attempts failed before testing anything: the first in 4 s in the lane worktree, whose 3.12 venv cannot resolve the docs extra (sphinx 9.2 needs Python 3.13); the second at the extension build, because the pre-made 3.13 venv of `writer-spans-check` had no maturin (`runs/check-quick-1.DONE`). It passed after maturin 1.16.0 was installed |
| CI on the branch push (tests, docs) | green |
| `dev_bench.py dev-cal --stages flag calibrate apply`, 3 rounds (apply targets gcal / fcal+xcal, `dev-cal-targets.json`, as #450) | `differences: []` in all three rounds |
| `dev_bench.py dev-smoke` (flag, calibrate, apply, image, selfcal), 3 rounds | 2 differences each round: `image/summary.json`, `selfcal/summary.json`. `recheck.py` (`runs/recheck.log`) swaps the worktree path in `_stable` of both, which leaves only `gemclean_sha256`, the hash of the extension binary, whose Rust changed. Every MS file after every stage, every table, FITS image and the flag, calibrate and apply summaries are equal |

## Cut timings (wall s per stage, `runs/<arm>/bench.json`; rounds run in order m1 b1 m2 b2 m3 b3 within each lane)

Phase seconds come from `phase_timer.py`, which wraps the same functions in
both arms. `putcol:FLAG` is every FLAG `putcol` of the stage: the block
writes and the flag-version saves' writes. `write_rows` is the flag stage's
block writes as `core_chunks.write_rows` sees them, FLAG and FLAG_ROW
included. The two lanes ran at the same time.

**dev-cal** (every calibrator scan, 1,024 channels; the MS read just after `dev_bench`'s copy):

| arm | flag | calibrate | apply | flag: putcol FLAG | flag: version saves | apply: putcol FLAG | apply: putcol CORRECTED_DATA |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| main 1 / 2 / 3 | 543.0 / 539.6 / 545.2 | 862.2 / 851.2 / 845.2 | 154.0 / 194.9 / 147.2 | 87.4 / 87.1 / 86.8 | 87.6 / 86.7 / 88.1 | 58.4 / 58.5 / 57.9 | 33.9 / 33.0 / 30.4 |
| branch 1 / 2 / 3 | 519.2 / 503.2 / 490.2 | 790.7 / 774.3 / 760.5 | 119.8 / 122.6 / 119.1 | 5.0 / 5.1 / 5.0 | 51.1 / 34.3 / 32.9 | 2.9 / 3.0 / 2.9 | 10.6 / 10.4 / 10.8 |
| mean change | 542.6 -> 504.2 (-7.1 %) | 852.9 -> 775.2 (-9.1 %) | 165.4 -> 120.5 (-27 %; -20 % without main run 2) | 87.1 -> 5.0 (17x) | 87.5 -> 39.4 | 58.3 -> 2.9 (20x) | 32.4 -> 10.6 (3x) |

Main's apply run 2 (194.9 s) is an outlier; without it main's apply mean
is 150.6 s and the fall 20 %. The flag kernel took 421-425 s on main and
426-438 s on the branch.
`write_rows` took 45.4 / 35.4 / 38.1 s on main and 10.8 / 37.5 / 11.6 s on
the branch. It is noisy; a likely cause, not verified, is that with #174's
overlap the main thread's writes share the host with the kernel's threads. In calibrate (rounds 1
and 3) the `putcol` of FLAG fell 58 -> 3 s, CORRECTED_DATA 41 -> 21 s and
MODEL_DATA 15 -> 5 s, with its kernel at 102 s in both arms. That is the
stage's 77 s.

**dev-smoke** (256 channels, the whole chain):

| arm | flag | calibrate | apply | image | selfcal | flag: putcol FLAG | flag: write_rows | apply: putcol FLAG |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| main 1 / 2 / 3 | 129.5 / 94.4 / 93.3 | 150.5 / 151.1 / 152.3 | 29.0 / 27.7 / 29.9 | 64.0 / 62.4 / 62.2 | 84.0 / 81.7 / 84.5 | 12.9 / 12.7 / 12.9 | 6.5 / 4.3 / 4.6 | 8.5 / 8.3 / 8.3 |
| branch 1 / 2 / 3 | 88.3 / 99.4 / 84.2 | 141.5 / 133.9 / 130.7 | 20.6 / 21.8 / 21.6 | 63.2 / 64.7 / 63.5 | 72.5 / 71.1 / 70.3 | 1.1 / 1.1 / 1.1 | 0.6 / 0.4 / 0.4 | 0.7 / 0.7 / 0.7 |

- Main's run 1 flag (129.5 s) includes a 36.9 s version save. That run's
  disk flush is an outlier; the other saves took 15.3-15.7 s on main and
  7.8-8.4 s on the branch.
- Sum of stages: 598 / 557 / 562 s on main, 527 / 531 / 509 s on the
  branch.

Peak RSS is equal in flag, calibrate, image and selfcal. In apply it is
0.3-0.4 GB higher on the branch: dev-smoke 4.62-4.82 against 5.00-5.12 GB,
dev-cal 5.29-5.32 against 5.70-5.71 GB. The branch holds no new
per-row memory (the span pattern is a few kB). The likely cause is #450's
overlapped apply, which is not verified here. With writes 3x faster, the
read-ahead chunk and the chunk being corrected may now be alive together
more often. The limit is still three chunks.

## What it means at D's size

The profile (`research/profile-flag-image.md`, row 7) put D's flag-stage
FLAG writes at 607 s and expected about 250 s back. On the cuts the FLAG
`putcol` falls 17-20x, because `runs`, the per-run lookups and the bit
loop were most of it. Since #174, the flag stage's block writes overlap the
kernel apart from the last one, so the stage wall falls by less than the
put time (dev-cal flag -38 s against -82 s of puts). Apply and calibrate,
whose writes sit on the critical path, fall 27 % and 9 % on dev-cal. A
full-size timing belongs to the next release gate.

## For the coordinator

- Branch `writer-spans` (cc298943 code; this note on top).
- The writer's casacore comparisons skip on nash: no frozen E3-E6 oracle
  runs or archive MSs there (`runs/pytest-writer.log`, 39 passed, 12
  skipped). The byte-identity evidence here is the dev fixtures' (the range
  path of flag, calibrate and apply) and the unit tests. The full local
  check, where those oracles exist, is left to the merge check.
  covers the whole-column and single-cell paths., based on main
  dfdeffbd. It touches only `core/src/ms_write.rs`, not `core/src/ms.rs`
  (#439). Ready to merge on ordinary checks. The full local check
  (archives, oracles) is left to the coordinator's merge check.
- On nash: the run root holds only logs and bench records (2.5 GB, mostly
  the image and selfcal outputs of the six dev-smoke arms). It and the
  worktrees `~/Worktrees/rang/writer-spans{,-main,-check}`, with their
  `.venv` and `target/`, can be deleted.
