# reader-reuse (#439, second step): numeric tiled reads scatter straight into the output

2026-12-10. Engineering change, no science claim: outputs must stay
byte-identical. Cut timings on the dev fixtures (host nash, shared), not
release timings.

## Starting point

Most of #439 was already on main: `reader-nozero` (merge 0f134509,
2026-12-09, `research/results/reader-nozero/`) allocates each read's output
once, reads evicted tiles into their old buffers (`read_at_into`), reuses
bucket buffers in StandardStMan and IncrementalStMan, and decodes booleans
straight into the cell. What it left: every tile still passed through a
tile buffer (the first 64 of each read zero-filled) and was copied from it
into the output.

What the fixtures' tiles allow: DATA, CORRECTED_DATA and MODEL_DATA are
tiled `[4, 64, 64]`, WEIGHT_SPECTRUM `[4, 128, 64]`, FLAG `[4, 256, 64]`
(casacore order, corr × chan × row) against cells of 256 or 1,024
channels, so a tile never maps to one contiguous stretch of the output; a
plain read into the output slice would apply only to UVW. A per-reader
tile pool across reads was not tried: the flag stage makes 10 read calls
on dev-smoke, so the first-fill zeroing it would remove is negligible, and
a process-wide pool already broke `core/tests/gemclean_memory.rs`.

## Change (`core/src/ms.rs`)

- `Tsm::read` of a numeric column whose rows are strictly ascending (ranges
  and the stages' row lists) goes to `read_ascending`: rows that share a
  hypercube and a tile along the row axis form a group; for each tile the
  region intersects, the group's runs (one per row per tile here, adjacent
  ones merged) are read with one vectored read (`readv`) whose targets
  are the output cells themselves, the gaps between them going into one
  reused scratch buffer (`read_pieces`). No tile buffer, no zero-fill per
  tile, no user-space copy; only the span from the first to the last byte
  needed is read, not the whole tile. Values of the other byte order are
  swapped in the output afterwards.
- Booleans (bit packed) and rows in any other order keep the tile cache
  (`read_cached`, the old code unchanged).
- Off Unix, `read_pieces` reads the span into the scratch buffer and copies
  the pieces out (the same bytes; the Windows cost is not measured).
- Safe Rust only: the output is still zeroed once at its size (no
  uninitialised read target in stable Rust); the carve into read targets
  uses `split_at_mut` and refuses pieces out of order. A short read fails
  with `read_at`'s message (unit test
  `read_pieces_scatter_the_span_and_refuse_short_reads`, gaps before,
  between and after pieces, adjacent pieces, reused scratch, and 3,000
  pieces, more than one `readv` takes).
- Not touched: `ms_write.rs` (#442 in flight), `read_at`/`read_at_into`.

## Checks

- `cargo test --lib ms::` on Windows (copy path) and on nash (vectored
  path): 10 passed.
- `tools/check_all.py --quick` on nash in a worktree of 9c4b2ec9 (inside
  `heavy_lock.py run --slots 8 --mem 16`; the 3,000-piece test was added
  after it and run with `cargo test --lib ms::` on nash): PASS, pytest 2507 passed / 79
  skipped (incl. `tests/test_sliced_read.py`: both tiled managers, both byte
  orders, tiles that do not divide the cells, ascending and non-ascending
  rows, channel slices), gain-hash and output-hash gates PASS; 1,957 s.
- CI on the branch (tests, docs): green on every pushed commit.
- `tools/dev_bench.py`: dev-cal `differences: []`; dev-smoke (3 pairs) and
  dev-img-3k list only `image/summary.json` and `selfcal/summary.json`,
  diffed by hand: the venv paths, the run paths, the GeMClean binary's
  SHA-256, wall times and the raw hash of `image-report.json` (which holds
  timings). Every MS column, flag file, table and FITS image is equal.
- `read_micro.py`: every pattern's bytes have the same SHA-256 in both arms.

## Measurement (nash, shared 8 slots, `--threads 8`, nice 19, ionice -c3)

Main arm: merge base dfdeffbd, built in its own worktree; branch 9c4b2ec9.
Runs one at a time, M B M B M B on dev-smoke, then one pair each of
dev-img-3k and dev-cal (`drive.sh`, `bench.sh`, `phase_timer.py`, which
adds apply's `applycal._read_chunk`; `compare.py`). Host load 3-32 from
other jobs (`.notes`). The quick check overlapped dev-smoke r1 and r2's main arm. Run root `nash:~/rang-data/outputs/20261210-reader-reuse`.
Receipts in `runs/` (`bench.json`, `phases.jsonl`, `.notes`),
`compare.json`, `micro/`.

### Read micro-benchmark (`read_micro.py`, dev-smoke MS copy, warm page cache, read calls only, 3 runs)

| pattern | main wall / user / sys (s) | branch wall / user / sys (s) | minor faults main → branch |
| --- | --- | --- | --- |
| range: DATA, FLAG, WEIGHT_SPECTRUM in 8,000-row ranges (3.98 GB) | 4.64-4.79 / 1.43-1.52 / 3.12-3.37 | 3.62-3.75 / 0.53-0.55 / 3.07-3.21 | 1.08 M → 0.97 M |
| rows: DATA and FLAG, 8 baseline blocks (2.75 GB) | 5.10-5.15 / 1.14-1.16 / 3.95-4.00 | 3.69-3.88 / 0.60-0.63 / 3.08-3.25 | 0.68 M → 0.67 M |
| rows_slice: DATA, quarter of the channels (0.61 GB) | 1.16-1.20 / 0.19-0.20 / 0.96-1.00 | 0.76-0.77 / 0.04 / 0.72-0.73 | 161 k → 149 k |

Read wall -22 %, -27 % and -35 %; user time falls 2.7-5x (the copy and the
tile zero-fill are gone). What remains is system time: the page-cache copy
in `readv` and the page faults of the output (zeroed once).

### Stages (s; read seconds from `phase_timer.py` and GeMClean's `seconds.read`)

| fixture, run | flag wall | flag read | apply wall | apply read | image wall | image read (GeMClean) | calibrate wall / read | selfcal wall / read |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| dev-smoke r1 main → branch | 95.4 → 94.9 | 3.00 → 2.62 | 28.0 → 28.1 | 3.20 → 2.82 | 63.9 → 62.3 | 4.10 → 3.18 | 159.8 → 149.5 / 11.64 → 10.22 | 82.0 → 78.2 / 1.78 → 1.22 |
| dev-smoke r2 | 98.3 → 100.5 | 3.22 → 2.56 | 27.5 → 27.0 | 3.28 → 2.68 | 64.0 → 63.5 | 4.10 → 3.40 | 147.9 → 147.4 / 11.70 → 10.32 | 86.4 → 80.0 / 1.79 → 1.30 |
| dev-smoke r3 | 96.4 → 93.5 | 3.07 → 2.49 | 27.8 → 27.4 | 3.35 → 2.62 | 63.8 → 63.2 | 4.08 → 3.31 | 150.8 → 146.1 / 11.94 → 10.63 | 83.0 → 81.3 / 1.79 → 1.25 |
| dev-img-3k r1 | - | - | - | - | 971.3 → 981.4 | 9.44 → 9.32 | - | - |
| dev-cal r1 | - | - | - | - | - | - | 960.4 → 932.6 / 172.92 → 160.26 (apply-reads inside calibrate 27.49 → 25.91) | - |

Read seconds fall in every run: flag -13 to -21 %, apply -12 to -22 %,
GeMClean on dev-smoke -17 to -22 %, calibrate -11 to -12 %, selfcal -27 to -31 %,
dev-cal calibrate -7 %. Stage walls move by less than the shared host's
run-to-run spread (flag 93.5-100.5 s), so no stage-wall claim. dev-img-3k's
GeMClean `seconds.read` is 9.44 → 9.32 s (it was 43-86 s on 2026-12-09):
since `gemclean-read-par` (#440, 32037f9c, on main before the base) GeMClean
reads chunks on several workers, so the serial copy this change removes is
off its critical path there; dev-smoke's smaller input still reads on one
worker (#453), where the same key falls about 20 %. Peak RSS equal per stage (dev-smoke apply 4.83 → 4.86 GB, the rest
within 0.01 GB; dev-img-3k image 18.08 GB both).

## Left for later

- System time is now most of the read: the page faults of the zeroed
  output (about 1 M per 4 GB) could go with an output buffer reused across
  reads by the caller (the Python reads hand the buffer to NumPy, so that
  is an API change) or a parallel read (#447, #401).
- Booleans still go through tile buffers (bit unpacking needs them).
- Windows takes the copy path (no `readv`); `ReadFileScatter` needs
  unbuffered, page-aligned I/O, not tried.
