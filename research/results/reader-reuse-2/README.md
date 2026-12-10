# reader-reuse-2 (#461, #460): boolean tiles without the tile cache; reads into reused buffers

2026-12-10. Engineering change, no science claim: outputs must stay
byte-identical. Cut timings on the dev fixtures (host nash, shared), not
release timings. Follow-up to `research/results/reader-reuse/` (#439).

Outcome: **#461 kept** (with one dated post hoc reading of the rule, below);
**#460 dropped** by the rule (peak RSS +0.27 to +1.03 GB per stage, no
stage read gain). The branch's code is 728c7631 plus clippy's
`is_multiple_of` (378a5d82); #460's code stays in the branch history
(9f4ecd67, 8422db5a, 455d956f) and is removed by 378a5d82.

## Decision rule (written before the runs, commit 8422db5a)

Two stacked commits, measured as three arms: `main` (merge base 505b0023),
`bool` (#461 alone) and `reuse` (#461 and #460). Each part is kept only if,
against the arm before it, with byte-identical outputs:

- the micro-benchmark patterns it targets (`flag_range`, `flag_rows` for
  #461; `range_reuse`, `rows_reuse` against `range`, `rows` for #460) fall
  in warm read wall by 10 % or more in every run, and
- on dev-smoke and dev-cal the read seconds of the stages it touches (flag
  `read`, apply `apply_read`, calibrate `read` and `apply_read`) have a
  median over the three runs that does not rise, and at least one falls by
  5 % or more, and
- no stage's peak RSS rises by more than 0.2 GB in the median.

A part that fails is dropped from the branch (the other then re-checked for
identity on its own).

## Changes

- **#461** (`core/src/ms.rs`, 728c7631): `Tsm::read` sends boolean columns
  with rows in ascending order to `read_ascending` too (before: every
  boolean read went through the tile cache, `read_cached`). Runs and
  pieces are counted in bits in the tile and bytes in the output (one pixel
  one unit on both sides); per tile and group of rows the bytes holding the
  group's bits are read once into a reused scratch buffer
  (`unpack_pieces`, one `read_at_into`) and each piece is unpacked straight
  into the output cells. `unpack_bits` decodes bit by bit up to a byte
  boundary and at the end, eight values at a time from a 256-entry table in
  between; `copy_pixels` (the cached path, non-ascending rows) uses it too.
  Unit tests: `unpack_bits_equals_the_bit_loop` (every byte value, bit
  offsets 0-23, lengths ending inside a byte, against `bits_into`),
  `unpack_pieces_read_the_span_and_refuse_short_reads`.
- **#460** (dropped; 9f4ecd67, 8422db5a, 455d956f): `Table::read_column_slice_into`
  / `read_rows_into` (a tiled column's cells into a caller's buffer; layout
  computed before any I/O, `Needs(n)` when the buffer is short), the
  extension's `MsTable.read_into` / `read_rows_into` and the same on
  `MsWriter` (flush, then the reader on the writer's directory, the
  writer's own reads on error; `ms_write.rs` untouched), a Python pool
  `core_ms.Buffers` (a buffer is free when its reference count says no
  array or view refers to it), and `reuse=True` in the flag stage's block
  reads (`core_tasks._read_flag`), apply's chunk reads
  (`applycal._read_chunk`) and calibrate's in-chain flag loop
  (`cal_chain`). **GeMClean was left out**: its read workers are in
  `core/src/gemclean/input.rs`, which this task was not to touch.

## Checks

- `cargo test --lib ms::` on Windows (copy path): 12 passed (both commits).
- `tools/check_all.py --quick` on Windows (glacier) at 9f4ecd67 (both
  parts): PASS in 2,093 s, pytest 2515 passed / 158 skipped, gain-hash and
  output-hash gates PASS, Linux leg 167 passed.
- `tools/check_all.py --quick` on nash in the worktree at 378a5d82 (the
  shipped code), inside `heavy_lock.py run --slots 8 --mem 16`: see
  "Final build" below.
- CI (tests, docs) on every pushed commit: green after e1d9894c (the first
  push, 8422db5a, failed `rust` on a clippy lint, fixed in e1d9894c).
- `tools/dev_bench.py`, every run against main's run of the same round:
  dev-cal `differences: []` for both arms in all three rounds. dev-smoke
  lists only `image/summary.json` and `selfcal/summary.json` in every
  round, the same two hashes per arm in all three rounds; diffed by hand
  (round 2): the venv paths, the run paths, the GeMClean binary's SHA-256,
  wall and predict seconds, apply time stamps and flag-version names, and
  the raw hash of `image-report.json` (which holds timings). Every MS
  column, flag file, table and FITS image is equal.
- `read_micro.py`: every pattern gives the same SHA-256 in every arm
  (`range_reuse` and `rows_reuse` the same as `range` and `rows`).

## Measurement (nash, `--threads 8`, nice 19, ionice -c3)

Arms built in their own worktrees (`build.sh`): main at 505b0023 (detached),
bool at 728c7631 (detached), reuse at the branch (455d956f for every reuse
run below). `drive.sh` ran one job at a time, each its own shared
heavy-lock hold (8 slots, 16 GB; micro 2 slots, 8 GB): the micro-benchmark,
then M B R on dev-smoke three times, then M B R on dev-cal three times.
Host load 5-21 from other jobs (`runs/*.notes`). Receipts: `runs/`
(`bench.json`, `phases.jsonl`, `.notes`), `compare.json` (`compare.py`,
phase records summed per stage), `micro/`, `drive.log`, `builds.log`.

Deviation: the first dev-smoke r1 reuse run (pool keeping up to 4 free
buffers per column, 8422db5a) peaked at flag 2.68 GB and apply 5.68 GB
against main's 1.89 and 4.86; the pool was changed to drop free buffers
too small for a read, keep at most 3 per column and release them when the
loops end (455d956f), the run set aside (`discarded/`) and the drive
restarted; r1 reuse was rerun after r2 main, so round 1's reuse run is not
in M B R order.

### Read micro-benchmark (`read_micro.py`, dev-smoke MS copy, warm page cache, read calls only, 3 runs; wall / user / sys s)

| pattern | main | bool (#461) | reuse (#460, through `read_into`) | minor faults |
| --- | --- | --- | --- | --- |
| `flag_range`: FLAG, 8,000-row ranges (0.31 GB) | 0.613-0.615 / 0.45 / 0.16-0.17 | 0.235-0.237 / 0.06-0.08 / 0.16-0.17 | - | 74 k all arms |
| `flag_rows`: FLAG, 8 baseline blocks (0.31 GB) | 0.654-0.656 / 0.45-0.47 / 0.19-0.21 | 0.280 / 0.08-0.10 / 0.18-0.20 | - | 75 k all arms |
| `range`: DATA, FLAG, WEIGHT_SPECTRUM (3.98 GB) | 3.395-3.418 / 0.50-0.54 / 2.86-2.92 | 2.906-3.054 / 0.15-0.16 / 2.76-2.91 | `range_reuse` 1.438-1.473 / 0.16-0.17 / 1.27-1.31 (reuse arm's `range` 3.021-3.029) | 971 k; reused 4-20 k |
| `rows`: DATA, FLAG, 8 blocks (2.75 GB) | 3.345-3.432 / 0.57-0.62 / 2.73-2.85 | 3.090-3.159 / 0.20-0.22 / 2.88-2.96 | `rows_reuse` 1.965-1.990 / 0.19-0.22 / 1.75-1.80 (reuse arm's `rows` 3.134-3.168) | 673 k; reused 0-33 k |

#461: FLAG reads -61 % (ranges) and -57 % (row blocks), user time 5-7x
lower: the per-bit decode loop and the tile cache's whole-bucket copies are
gone. #460: with the buffer kept, the read's page faults go (971 k to under
21 k) and the read halves (-52 % ranges, -37 % row blocks); this is the
best case, one buffer per column kept across every read.

### Stages (s; read seconds from `phase_timer.py`, three runs, main / bool / reuse)

| fixture, stage | main | bool (#461) | reuse (#461 + #460) |
| --- | --- | --- | --- |
| dev-smoke flag `read` | 2.53, 2.49, 2.62 | 2.13, 2.13, 2.10 | 2.31, 2.12, 2.32 |
| dev-smoke calibrate `read` | 10.81, 10.84, 10.70 | 10.99, 10.62, 10.70 | 10.83, 10.90, 10.75 |
| dev-smoke calibrate `apply_read` | 2.60, 2.60, 2.75 | 2.35, 2.30, 2.21 | 1.72, 1.73, 1.81 |
| dev-smoke apply `apply_read` | 2.63, 2.58, 2.70 | 2.34, 2.28, 2.21 | 2.18, 2.10, 2.11 |
| dev-smoke selfcal `read` | 1.21, 1.15, 1.22 | 1.03, 1.00, 1.08 | 1.06, 1.04, 1.05 |
| dev-cal calibrate `read` | 171.75, 169.97, 171.27 | 168.45, 170.94, 167.82 | 168.74, 165.30, 182.66 |
| dev-cal calibrate `apply_read` | 20.65, 20.59, 24.05 | 20.14, 20.66, 20.68 | 20.49, 19.83, 19.99 |
| peak RSS (GB, every run): dev-smoke flag / apply / calibrate | 1.89 / 4.65-4.86 / 4.45 | 1.89 / 4.65-4.86 / 4.45 | 2.16 / 5.68 / 4.45 |
| peak RSS (GB): dev-cal calibrate | 5.31 | 5.31 | 6.34 |
| stage walls: dev-smoke flag; dev-cal calibrate | 96.4, 92.2, 93.5; 668.4, 667.5, 686.8 | 93.7, 96.2, 89.7; 653.2, 679.5, 731.3 | 125.0, 91.0, 92.2; 678.5, 643.0, 670.6 |

Stage walls move by less than the shared host's spread (dev-cal calibrate
653-731 s within one arm): no stage-wall claim. Read calls per stage on
dev-smoke: flag 10 (5 blocks of DATA and FLAG), apply 3 chunks, calibrate
36 + 136.

### The rule applied

**#461 (bool against main).** Micro: `flag_range` -61 %, `flag_rows` -57 %
in every run (pass). Medians of the stages' read seconds: dev-smoke flag
2.53 -> 2.13 (-16 %), calibrate `read` 10.81 -> 10.70, calibrate
`apply_read` 2.60 -> 2.30 (-12 %), apply `apply_read` 2.63 -> 2.28 (-13 %);
dev-cal calibrate `read` 171.27 -> 168.45 (-1.6 %) and `apply_read`
**20.65 -> 20.66 (+0.01 s, +0.05 %)**. Peak RSS equal everywhere (pass).
Read as written, the rule fails on that one median: it rises by 0.01 s.
Post hoc (2026-12-10, after the runs, labelled as such): #461 is kept,
because that rise is 0.05 % against a run-to-run spread of 0.5 s in the
same arm (20.14-20.68) and main's own 20.59-24.05, while every other
median falls and the micro-benchmark gives -57 to -61 % with equal bytes.
The coordinator may hold the rule as written and drop it; the branch
without #461 is main.

**#460 (reuse against bool).** Micro: `range_reuse` -52 %, `rows_reuse`
-37 % (pass). Stage reads: dev-smoke flag median 2.13 -> 2.31 (rises),
dev-cal calibrate `read` 168.45 -> 168.74 (rises); calibrate `apply_read`
on dev-smoke -25 %, apply `apply_read` -7 %, dev-cal `apply_read` -3 %.
Peak RSS +0.27 GB (flag), +0.82 GB (apply), +1.03 GB (dev-cal calibrate),
in every run (fails twice). **Dropped** (378a5d82).

Why the peak rises is not measured. The likely reading: a buffer released
by the kernel thread stays in the pool until the next read takes it,
where before it was returned at once, so in the overlapped loops one
chunk's inputs live on while the previous partial is written; and with 5
flag blocks and 3 apply chunks on dev-smoke, few reads find a free buffer
of the right size. The micro-benchmark's gain needs many reads of one size
into a buffer nothing else holds.

## Final build (the shipped code, 378a5d82)

Built on nash at 378a5d82 (`build.sh final`, 433 s) after the drive:

- `read_micro.py` (`micro/final.json`): every pattern's SHA-256 equals
  main's; warm walls `range` 2.87-2.92 s, `rows` 2.90-2.92 s,
  `flag_range` 0.232-0.233 s, `flag_rows` 0.271-0.272 s.
- `tools/check_all.py --quick` in the nash worktree, under
  `heavy_lock.py run --slots 8 --mem 16`, nice 19, ionice -c3: PASS in
  2,093 s (2,404 s with lock wait); pytest 2569 passed / 81 skipped, cargo
  test 418 + 23 passed, gain-hash gate PASS, output-hash gate PASS
  (linux-x86_64, reference 6052f6ab).

The dev-fixture runs above used 728c7631 for the bool arm; 378a5d82
differs from it only by `!bit.is_multiple_of(8)` for `bit % 8 != 0`.

## Left for later

- #460 stays open: the page faults are still about half of a large read.
  A reuse that does not extend buffer lifetimes (a buffer handed back by
  the consumer, or reads into the consumer's own output, as GeMClean's
  read workers could do in `input.rs`) would need its own measurement.
- Rows in any other order (booleans and numbers) still take the tile cache.

## For the coordinator

- Branch `reader-reuse-2` at the commit that adds this note: #461 only in
  code (`core/src/ms.rs`), byte-identical on dev-smoke and dev-cal (three
  rounds each) and in the micro-benchmark; no change to `ms_write.rs` or
  `gemclean/input.rs`.
- #461's keep rests on a post hoc reading of one median (+0.01 s); drop
  728c7631 and 378a5d82's code if the rule is held as written.
- #460 measured and dropped (peak RSS); keep the issue open with this note.
- Quick checks: Windows at 9f4ecd67, nash at 378a5d82 (above); the full
  local check is left to the merge check.
