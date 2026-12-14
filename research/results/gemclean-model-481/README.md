# gemclean-model-481 (#481, the Rust half): gemclean's model column, written without reading it first

Status: implemented and measured on a cut (2026-12-14, host glacier). An
engineering change under the Claims rule for speed-ups: byte-identical
outputs, timings on a small cut, no full-size run. The Python half
(`core_model.write_model_data`, the pipeline's path) is
`research/results/model-write-481/README.md`; this is the function issue #481
names, `write_model_column` in `core/src/gemclean/predict.rs`, which only the
`gemclean` binary reaches (`-predict`, or its own model update after imaging).

## 1. What changed

`write_model_column`, for an existing column: in a chunk whose selected rows
are consecutive, when every channel has a model image, only that run of rows
is written (zeros, then the two parallel hands) and nothing is read. Any
other chunk (a gap in the rows, such as an autocorrelation between them, or a
channel without a model image, whose old cells are kept) is read, changed and
written whole, as before. A chunk without a selected row is skipped, as
before. An added column is initialised as before.

Not changed:

- **The chunk grid and the flush per chunk.** Chunks still start at each
  block's first selected row and each chunk that holds a selected row gets
  one put and one flush: `table.lock`'s sync record counts the flushes that
  wrote, so fewer would change that file
  (`research/results/model-write-481/README.md`, section 2).
- **`complex_bytes`** still converts on one thread, and `Written`, the stderr
  line and the report are as they were.

The old path is kept behind an internal `Layout { read_first: true }` (no
option, no variable) as the identity test's reference; `Layout` also sets the
chunk and block sizes for the test.

## 2. Identity

- Rust test `gemclean::predict::tests::runs_of_rows_are_written_unread_with_the_same_bytes`:
  60 rows of 5 channels, MODEL_DATA present in tiles of 5 rows, chunks of 8
  rows, both paths on byte copies of one MS. One block: a run ending inside a
  chunk, a run starting inside one, two wholly selected chunks, a chunk with
  no selected row and a chunk with a gap. Blocks of 20 selected rows (the
  chunk grid starts again at rows 24 and 57). A partial channel map. An added
  column. Every file of the MS is equal byte for byte, `table.lock` included.
  Chunks read: 6 before, 1 after (the gap); 9 and 1 with the blocks; 6 and 6
  with a partial channel map; none for an added column.
- glacier, stop28 `h5.ms` (1,814,400 rows, 8 channels, 4 correlations;
  MODEL_DATA 464 MB in 7 chunks of 262,144 rows): main 6eebfe6c against
  branch 26a844be, each run on a fresh copy of one prepared MS. All 16 runs
  (4 shared, 12 exclusive; imaging with the model update, and `-predict`)
  leave one MS: 67 files, one SHA-256 per file (`ms_sha256` bb89dd805435...),
  `table.lock` included and different from the prepared MS's (the flushes
  were counted alike). The 5 FITS of the imaging runs are equal in all 8.
  These runs write the model the preparation run had already put in the
  column, so MODEL_DATA's file is the prepared one in both arms and they
  cannot show a cell left unwritten.
- The same with new values (`glacier/run.py other`, `other.jsonl`, shared):
  a second model (2,000 components) predicted with each binary into a fresh
  copy of the prepared MS. MODEL_DATA's file (`table.f4_TSM1`) and
  `table.lock` change, no other file does, and all 67 files are equal
  between the two binaries.
  **This MS has no autocorrelations: all 7 chunks are wholly selected.**
  Runs that start or end inside a tile are covered by the Rust test only.
- `python tools/check_all.py --quick` on glacier: PASS, references unchanged
  (section 4).

## 3. Timings

Cut timings on glacier, stop28 `h5.ms` copied off D:, 2048² at 1.5″, Briggs
0.5, Stokes I, 20,000 components, `-mgain 0.9`, `-j 8`, **one exclusive
`heavy_lock.py run` hold** (night window), 3 interleaved repetitions
(`glacier/run.py`, `glacier/time.jsonl`; within a repetition main ran before
the branch, each mode in turn). The model column is written by
default (`-update-model-required`; `-no-update-model-required` turns it off),
and `-predict` writes it without imaging. The column exists before every
timed run (one preparation run with main's binary added it), and every run
starts from a fresh copy of that MS, **which leaves the whole MS in the page
cache**: the read avoided is a memory copy here, not disk I/O.

| | main 6eebfe6c | branch 26a844be |
| --- | --- | --- |
| `-predict`, wall (s) | 2.13, 2.12, 2.10 (median 2.12) | 2.03, 2.01, 1.95 (median 2.01) |
| imaging + model update, wall (s) | 9.93, 10.79, 9.57 (median 9.93) | 9.97, 10.33, 9.87 (median 9.97) |
| of which the model write (s) | 2.62, 3.00, 2.19 (median 2.62) | 2.52, 2.52, 2.45 (median 2.52) |
| peak working set (MB) | 1,221 / 1,619-1,623 | 1,221 / 1,616-1,623 |

- **`-predict`: 0.11 s less at the median (5 %)**, the same sign in all three
  pairs (0.10, 0.11, 0.15 s) and the arms' ranges (0.03 and 0.08 s) do not
  overlap. The step is the UVW read, the predict, the fill and the write of
  464 MB; the read avoided is 464 MB out of the page cache.
- **Imaging with the model update: null.** Wall 9.93 against 9.97 s at the
  median, ranges overlapping; the write inside it 2.62 against 2.52 s with
  main's range (0.81 s) wider than the difference. A 0.1 s gain is below
  this run's scatter.
- Peak working set does not move (the predict's and the imaging's buffers
  set it, not the 64 MB chunk).
- The shared smoke pair before it (`-j 4`, 4 slots, `glacier/smoke.jsonl`):
  `-predict` 2.33 against 2.19 s, imaging 15.55 against 15.44 s, one run each.

On a cold or larger MS the read avoided is disk I/O (one pass over the
column); this cut does not measure that, and no full-size run was made.

## 4. Checks and files

- `python tools/check_all.py --quick` (glacier, inside
  `heavy_lock.py run --slots 4 --mem 12`, PowerShell): FAIL on 26a844be
  (1,798 s, cold worktree; clippy 1.93 `type_complexity` on the test's case
  table, everything else passed), PASS on 924b3860 (1,507 s): core tests 453
  passed, pytest 2,729 passed / 174 skipped / 1 xfailed, gain-hash and
  output-hash gates PASS with unchanged references, Linux leg (clippy, 167
  tests) passed. 924b3860 differs from the timed binary's commit 26a844be in
  test code only.
- `glacier/run.py` (what ran), `time.jsonl` and `time.log` (the exclusive
  runs), `smoke.jsonl` (the shared pair), `other.jsonl` (the second model), `prepare.json` (the preparation run
  and the prepared MS's file hashes), `binaries.sha256`.
- The run root (`~/Build/tmp/20261214-gemclean-model-481`: the MS copies,
  both binaries, the images) is removed.

## 5. For the coordinator

- Issue #481 as written is now done on both paths; the branch does not close
  it (no comment was posted).
- The gain is small and only `-predict` shows it: the imaging run's own
  scatter hides 0.1 s. No full-size or cold-cache figure; a run by hand with
  the default model update on a large MS not in the cache is where the read
  avoided would count.
- `complex_bytes` still converts on one thread (the audit's fourth claim);
  not measured here.
- A chunk with autocorrelations between the selected rows still reads (the
  rule is one run per chunk, as in Python). Writing several runs per chunk
  would cover an MS with autocorrelations, but each run is a put on its own
  and the tiles' bytes must be shown equal; not done.
- The full local check (oracles, archives) was not run: left to the merge
  check.
