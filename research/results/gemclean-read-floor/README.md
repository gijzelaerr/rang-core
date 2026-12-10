# gemclean-read-floor (issue #453): a worker floor for GeMClean's MS read

Engineering change (AGENTS.md, Claims): byte-identity on the dev fixtures and
timings on small cuts. Branch `gemclean-read-floor`, code commit `d4353f8f`;
base main `c85a3717`. Follow-up to #440 (`research/results/gemclean-read-par/`).
Host nash, shared 8 slots (`heavy_lock.py run --slots 8 --mem 24`), `--threads 8`
per arm, nice 19 / ionice -c3, arms interleaved (main-1, branch-1, main-2,
branch-2, main-3, branch-3), other jobs on the host. These are **cut timings**,
not full-size ones.

## Numbers

| fixture | GeMClean `seconds.read` main -> branch | image stage main -> branch | image peak RSS main -> branch | identity |
| --- | --- | --- | --- | --- |
| dev-smoke (298,809 rows x 256 ch; floor applies: 1 -> 4 workers) | 3.94 / 3.87 / 4.40 -> 1.16 / 1.19 / 1.28 s (3.4x) | 63.6 / 63.1 / 70.9 -> 58.9 / 60.1 / 61.4 s | 1.69 -> 1.93 / 1.86 / 1.80 GB | every stage's files and the MS after every stage equal; `summary.json` equal normalised |
| dev-img-3k (439,425 rows x 1,024 ch; control: 6 workers in both arms) | 9.32 / 9.21 / 9.23 -> 9.05 / 8.83 / 9.48 s (unchanged) | 993.6 / 978.5 / 987.8 -> 984.6 / 972.4 / 996.0 s | 18.08-18.10 -> 18.08-18.09 GB | every FITS and report equal; `summary.json` equal normalised |

dev-smoke's image read is 3.4x faster for 0.11-0.24 GB more image-stage
peak RSS. The selfcal images read the same way. #440's first build, with no
output bound (8 workers), read it in 1.3-1.4 s for +0.6-0.9 GB, so the floor
of four gets most of that speed for about a third of the memory. Main's read
is now 3.9-4.4 s against #440's 6.5-6.7 s (main moved on since `fb8aa11e`),
and dev-img-3k's 9.2-9.3 s against 63 s before #440.

## 1. Design

`read_workers` (`core/src/gemclean/input.rs`) gave
`min(by_budget, by_output)` clamped to `[1, threads]`, where `by_budget` is
2 GiB of complex cells in flight over one chunk's cells and `by_output` is
the output's bytes over three times a chunk's cells. It now gives
`max(by_output, floor)`, then the same `min(by_budget)` and clamp, with
`floor = min(READ_FLOOR_WORKERS = 4, READ_FLOOR_BYTES (1 GiB) / chunk cells)`.

- **Why 4:** with one worker dev-smoke read in about 4-6.5 s; with eight it
  read in 1.3 s for +0.6-0.9 GB (about 0.1 GB per extra 164 MB chunk). Four
  takes most of the speed. Two would leave about half of it, and the
  memory saved (about 0.2 GB) does not matter next to any stage's peak.
- **Why 1 GiB:** a count alone is not a memory bound. Chunks reach 256 MiB of
  cells (D's 4,096 channels), counted at 3x while formed. With 1 GiB of
  cells the floor adds at most about 3 GiB in flight in the worst case
  (a wide-channel MS with a tiny selection), and still allows four of D's
  chunks. The floor (at most 1 GiB) is always under the 2 GiB budget, so
  the budget still bounds everything.
- **Unchanged:** the thread count (`-j 1` stays serial), the chunk count,
  a source read through the extension, and `-reorder`'s sink. Where the
  output bound already allows four or more (dev-img-3k: 6; D: the budget's
  8), the count is unchanged.

Worker counts, worked out from fixture sizes and not logged per run:
- dev-smoke: chunks of 20,000 rows x 256 ch x 4 corr, 164 MB of cells (15
  chunks). The target's 151k rows give 0.46 GB out, so `by_output = 0`
  (one worker); the floor makes it 4.
- dev-img-3k: chunks of 8,192 rows, 256 MiB of cells; 5.4 GB out, so
  `by_output = 6`, above the floor.

The count is not written to any report (they are hashed).

## 2. Byte-identity

- Unit tests: `read_workers_follow_the_budget_the_output_and_the_pool`
  covers the floor:
  - dev-smoke's sizes give 4, dev-img-3k's give 6;
  - it is limited by the threads (2, 1) and by the 1 GiB (two 512 MiB
    chunks; one of 1.5 GiB).

  The old assertion `(256 MB, 1 MB, 16) == 1` is now 4.

  `parallel_chunks_equal_one_chunk_and_the_sink` now also reads with the
  default workers in 1- and 4-thread pools, where the floor sets the
  count, bit-equal to one chunk.
- dev-smoke (`tools/dev_bench.py`, every stage's outputs and the MS after
  every stage, `--expect` main-1):
  - main-2 and main-3: `differences: []`;
  - branch-1..3: `image/summary.json` and `selfcal/summary.json` only.

  Those two differ by the venv path, the run paths, the binary's SHA-256
  (`gemclean_sha256`) and the raw hash of the report, whose wall times
  `dev_bench` already drops. With `dev_bench._stable` applied, `gemclean`
  and `gemclean_sha256` dropped and the arm's venv and run directory read as
  main's (`summary_equal.py`), both summaries are equal for every run.
- dev-img-3k (112 hashed files): main-2 and main-3 `differences: []`;
  branch-1..3 `image/summary.json` only, equal under the same normalisation;
  every FITS and report equal.

## 3. Memory

`core/tests/gemclean_memory.rs` (4 tests, frozen heap bounds) passes on
`d4353f8f` (glacier, `cargo test --release --test gemclean_memory`). dev-smoke
image peak RSS: 1.69 GB in every main run, 1.80-1.93 GB with the branch
(the read's transient is now the stage's peak). dev-img-3k: 18.08-18.10 GB in
both arms.

## 4. Timings (cut timings, nash)

dev-smoke, stage seconds (image read from `run/image/*/image-report.json`):

| Run | flag | calibrate | apply | image | selfcal | sum | image read | image peak RSS |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| main-1 | 100.6 | 159.3 | 39.4 | 63.6 | 80.0 | 442.9 | 3.94 | 1.69 GB |
| branch-1 | 90.6 | 154.3 | 40.2 | 58.9 | 78.6 | 422.6 | 1.16 | 1.93 GB |
| main-2 | 89.6 | 159.8 | 40.8 | 63.1 | 83.5 | 436.8 | 3.87 | 1.69 GB |
| branch-2 | 90.3 | 160.1 | 38.9 | 60.1 | 81.5 | 430.9 | 1.19 | 1.86 GB |
| main-3 | 92.1 | 150.5 | 42.9 | 70.9 | 83.6 | 440.0 | 4.40 | 1.69 GB |
| branch-3 | 86.3 | 156.9 | 39.6 | 61.4 | 83.3 | 427.5 | 1.28 | 1.80 GB |

Flag, calibrate and apply do not touch the changed code; their spread is the
shared host's load.

dev-img-3k image stage (CORRECTED_DATA, 3,072^2, D's multiscale):

| Run | `seconds.read` | weights | stage | peak RSS |
| --- | ---: | ---: | ---: | ---: |
| main-1 | 9.32 | 35.9 | 993.6 | 18.08 GB |
| branch-1 | 9.05 | 31.4 | 984.6 | 18.09 GB |
| main-2 | 9.21 | 30.2 | 978.5 | 18.10 GB |
| branch-2 | 8.83 | 31.0 | 972.4 | 18.08 GB |
| main-3 | 9.23 | 34.0 | 987.8 | 18.09 GB |
| branch-3 | 9.48 | 37.7 | 996.0 | 18.09 GB |

## 5. Files and run paths

`nash.sh` (sources, builds, interleaved arms; the branch came to nash as a
git bundle before it was pushed), `summary_equal.py` (the normalised
summary comparison). `nash/` holds `bench.log`, the build logs, and per run
the `.out` summary, `bench.json` and the `/usr/bin/time -v` files.

nash run root: `~/rang-data/outputs/20261210-gemclean-read-floor` (`src-main`
at `c85a3717`, `src-branch` at `d4353f8f`, targets, venvs, `bench/`; 13 GB).
Its receipts are collected here and it is safe to delete.
