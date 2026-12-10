# gemclean-read-par (issue #440): parallel MS read, identity, cut timings

Engineering change (AGENTS.md, Claims): byte-identity on the dev fixtures and
timings on small cuts. Branch `gemclean-read-par`, code commit `eb07ae0f`
(the second build, "v2"); base main `fb8aa11e`, against which identity was
measured (not the later main the branch was merged with). Host nash, shared
8 slots, `--threads 8` per arm, nice 19 / ionice -c3, arms interleaved, other
jobs on the host. These are **cut timings**, not full-size ones.

## Numbers (v2, `eb07ae0f`)

| fixture | `seconds.read` main -> branch | image stage main -> branch | peak RSS main / branch | identity |
| --- | --- | --- | --- | --- |
| dev-img-3k (439,425 rows x 1,024 ch) | 63.0 / 64.3 / 63.2 -> 15.5 / 14.7 s (4.2x) | 1,040.7 / 1,037.7 / 1,043.1 -> 1,010.3 / 993.1 s | 18.08-18.09 / 18.08-18.09 GB | every FITS and report equal |
| dev-smoke (image stage; selfcal's images read alike) | 6.7 / 6.5 / 6.7 -> 6.4 / 6.1 s (no gain) | 68.2 / 65.2 / 65.9 -> 65.5 / 64.7 s | 1.69 / 1.69 GB | every stage's files and the MS after every stage equal |

The first build (v1, `32037f9c`, no output-size cap; `nash/v1-dev-img-3k`
and `nash/dev-smoke/branch-1`, `branch-2`) read faster but held more memory
on the small fixture:

| fixture | v1 `seconds.read` | v1 image stage | v1 image peak RSS |
| --- | --- | --- | --- |
| dev-img-3k | 12.3 / 12.1 s (5.2x) | 1,000.8 / 985.5 s | 18.09 GB |
| dev-smoke | 1.4 / 1.3 s (5x) | 63.0 / 60.3 s | 2.61 / 2.28 GB (main 1.69) |

v2 caps the chunks in flight at the output's size (below), which keeps the
read's peak under twice the output: dev-smoke's image peak RSS stays at
1.69 GB, and its read stays as slow as main's. That the cap leaves about one
worker at dev-smoke's size is inferred from the unchanged read time, not
measured. At D size (43 GB of output) the output cap does not bind; the
2 GiB budget does. Open point: a floor of two to four workers would likely
get dev-smoke's 5x back for a few hundred MB; not tuned here.

The other dev-smoke stages do not touch the changed code; their spread is the
shared host's load (branch-4: calibrate 233.7 s and apply 74.7 s against
168.9-176.3 s and 53.2-54.3 s in every other run).

## 1. Design

`input::read_ms` (no sink) in `core/src/gemclean/input.rs`:

1. The row masks of every chunk (FIELD_ID, ANTENNA1/2, DATA_DESC_ID, and
   SCAN_NUMBER / UVW when cut on) are read on the pool and kept; before, they
   were read twice, serially.
2. The selected rows per chunk give each chunk a fixed place in the output
   arrays, which are allocated once at their size (filled with zeros on the
   pool).
3. W workers (`rayon::scope`) each take the next chunk index in row order
   (an atomic counter: the reads stay near-sequential, at most W chunks are in
   memory) and run the unchanged per-chunk code (read and decode FLAG_ROW,
   UVW, the data column, FLAG and the weights; the gains; Stokes per row on
   the pool) into that chunk's disjoint slices. The first error in row order
   is returned. W (`read_workers`) is the pool's threads, capped twice: the
   chunks in flight hold at most `READ_BUDGET_BYTES` (2 GiB) of complex
   cells, and, counting a chunk at `READ_CHUNK_FACTOR` (3) times its cells
   while formed, at most the output's bytes (12 per selected visibility);
   at least one. At D's 4,096 channels a chunk is 256 MB of cells, so 8
   chunks, about 5 GB transient, against 43 GB of Stokes I and weights.
4. A source read through the extension (`gemclean_main_source`, whose
   `RowSource` takes the GIL per call) and `read_ms_chunks` (`-reorder`'s
   sink, which takes chunks in row order) stay on the calling thread: issue
   #447 for the sink.

`spectral::select_channels` and `spectral::average_channels` (inside
`seconds.read` when `-channel-range` or `-average-channels` is given; the
D round-1 dump recipe in `docs/agents/dev-fixtures.md` averages 4) compute
each output cell on the pool with `unzip_into_vecs`, the same sums over the
group's channels in the same order.

`core/src/ms.rs` is untouched (the reader is called as it is; #439 changes its
tile reads). The output arrays' zero fill in step 2 is the counterpart of the
old per-chunk `out.vis.resize`.

## 2. Byte-identity

- Unit test `parallel_chunks_equal_one_chunk_and_the_sink`: 23 rows in chunks
  of 2 (unselected rows inside a chunk, a chunk with no selected row, a short
  last chunk) against one chunk, at 1 and 4 workers (forced through the
  `workers` override, so the output-size cap does not hide the parallel
  path), and the sink path: every bit of uvw, row flags, visibilities and
  weights equal.
- dev-img-3k, v2 (`nash.sh`, `tools/dev_bench.py`, 112 hashed files,
  outputs and MS): main-2 and main-3 against main-1 `differences: []`;
  branch-3 and branch-4 one difference, `image/summary.json`. With
  `dev_bench._stable` applied, `gemclean` and `gemclean_sha256` (the binary)
  dropped and `venv-branch` read as `venv-main`, the summaries are equal
  (checked on nash for both arms); every FITS is equal.
- dev-smoke, v2 (635 hashed files, every stage's outputs and the MS after
  every stage): main-2 and main-3 `differences: []`; branch-3 and branch-4
  two differences, `image/summary.json` and `selfcal/summary.json`, equal
  under the same normalisation. v1 (branch-1, branch-2): the same two.
- Glacier receipts (`s3/`), not tied to `eb07ae0f`: `s3.log` (2026-12-09
  23:29) is from the first build; the `*-dump-lines.txt` and `*-avg.sha256`
  files were collected at 01:29 without a recorded build. S3 (`s3.sh`,
  `-j 8`; 1,814,400 rows x 8 channels, 91 chunks), each arm dumping its own
  replay from s3.ms and replaying it (`-auto-mask 5`, f32, 3 cycles): dump 33
  files and replay 8 FITS identical. With `-channel-range 1 7
  -average-channels 2` (the averaging path; 2,048^2 x 2", `-niter 2000
  -mgain 0.9 -auto-threshold 3 -channels-out 2 -join-channels -j 8`): 15
  FITS identical. The output-hash gate passed on glacier on the first build.
  S3's data was on D:, which is no longer used, so S3 was not rerun on
  `eb07ae0f`; identity for this commit rests on the unit test and the nash
  v2 runs above.

## 3. Memory

`core/tests/gemclean_memory.rs` (4 tests, frozen heap bounds) passes on
`eb07ae0f` on nash (`cargo test --release --test gemclean_memory`, 469 s with
the build, `nash/memtest2.log`), and passed on Windows (glacier) on the first
build. dev-img-3k peak RSS 18.08-18.09 GB in all runs (set after the read);
dev-smoke image 1.69 GB in v2 and main.

## 4. Timings (cut timings, nash)

dev-img-3k image stage (CORRECTED_DATA, 3,072^2, 8 channels out, D's
multiscale with `-auto-mask 5`); the fixture copy is fresh, so the MS is in
the page cache and the read is CPU-bound. Order: main-1, v1 branch-1,
branch-2, main-2, then after the v2 build branch-3, main-3, branch-4.

| Run | build | `seconds.read` | weights | PSFs and beams | GeMClean wall | stage | peak RSS |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| main-1 | fb8aa11e | 63.0 | 29.2 | 141.8 | 1,026.0 | 1,040.7 | 18.09 GB |
| main-2 | fb8aa11e | 64.3 | 30.1 | 141.9 | 1,025.1 | 1,037.7 | 18.09 GB |
| main-3 | fb8aa11e | 63.2 | 27.9 | 139.4 | 1,029.3 | 1,043.1 | 18.08 GB |
| branch-3 | eb07ae0f | 15.5 | 35.5 | 141.9 | 996.4 | 1,010.3 | 18.09 GB |
| branch-4 | eb07ae0f | 14.7 | 31.0 | 139.5 | 979.0 | 993.1 | 18.08 GB |
| v1 branch-1 | 32037f9c | 12.3 | 36.7 | 140.4 | 985.3 | 1,000.8 | 18.09 GB |
| v1 branch-2 | 32037f9c | 12.1 | 30.6 | 139.8 | 971.5 | 985.5 | 18.09 GB |

v2 read 63.0-64.3 -> 14.7-15.5 s (4.2x at 8 threads); stage
1,037.7-1,043.1 -> 993.1-1,010.3 s.

dev-smoke (5 stages; image read from the image stage's `image-report.json`,
selfcal's images read the same):

| Run | build | flag | calibrate | apply | image | selfcal | image read | image peak RSS |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| main-1 | fb8aa11e | 95.6 | 173.7 | 54.3 | 68.2 | 92.4 | 6.7 | 1.69 GB |
| main-2 | fb8aa11e | 95.9 | 169.2 | 54.0 | 65.2 | 96.4 | 6.5 | 1.69 GB |
| main-3 | fb8aa11e | 101.1 | 170.5 | 54.2 | 65.9 | 93.4 | 6.7 | 1.69 GB |
| branch-3 | eb07ae0f | 96.6 | 168.9 | 53.2 | 65.5 | 90.9 | 6.4 | 1.69 GB |
| branch-4 | eb07ae0f | 93.2 | 233.7 | 74.7 | 64.7 | 90.8 | 6.1 | 1.69 GB |
| v1 branch-1 | 32037f9c | 100.6 | 169.6 | 64.7 | 63.0 | 85.6 | 1.4 | 2.61 GB |
| v1 branch-2 | 32037f9c | 99.3 | 176.3 | 54.1 | 60.3 | 87.2 | 1.3 | 2.28 GB |

S3 dump on glacier (`-j 8`, shared 8, one run each, cut timing): wall
47.4 -> 37.5 s on the first build (`s3/s3.log`); a later pair without a
recorded build read 3.13 -> 1.42 s, wall 36.8 -> 34.7 s
(`s3/*-dump-lines.txt`).

At D size the read was 164 MB/s on one core; with 8 to 16 workers it should
reach the disk (276 MB/s each way was seen during the chain's copy), so the
issue's 300-450 s estimate stands but is not measured here: the full-size
image is timed at the next release gate.

## 5. Files and run paths

`nash.sh` (builds and interleaved arms), `s3.sh` (glacier S3 identity),
`s3/` (glacier receipts), `nash/` (per run: `bench.json`, `/usr/bin/time -v`
files, the `.out` summaries; the bench, build and memory-test logs;
`nash/v1-dev-img-3k` the first build's dev-img-3k runs).

nash run root: `~/rang-data/outputs/20261209-gemclean-read-par` (`src-main`
at `fb8aa11e`, `src-branch` at `eb07ae0f`, targets, venvs, `bench/`,
`bench-v1/`; about 15 GB), collected here and safe to delete.
