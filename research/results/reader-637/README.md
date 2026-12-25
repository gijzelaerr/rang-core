<!-- SPDX-License-Identifier: MIT -->
# Tiled column reads on several threads (#637)

2026-12-25 · cloud container (4 cores, 15 GB, ext4), Linux · base
`fdd42285`. Engineering change ([AGENTS.md](../../../AGENTS.md), Claims):
the same arrays, timings on a small cut. **Every timing here is indicative;
the speed claim waits for nash.** The writes are in
[writer-637](../writer-637/README.md), which also gives the R0s figures.

## Cause

A solve or an apply reads a chunk of a column in one call, and
`Tsm::read_ascending` did it on one thread. With the file in the page cache
that is CPU work: copying, and unpacking booleans from bits.

## Change

`Tsm::read_ascending` (`core/src/ms.rs`) splits a read of 8 MiB or more by
rows. Each piece holds whole tiles along the row axis and at least 4 MiB of
output; a rayon thread reads it with its own file handle into its own part of
the output (`read_piece`, the old loop). Smaller reads, one thread, rows out
of order (`read_cached`) and the other storage managers are as before.

- **Errors.** Every piece's result is checked before the array is returned,
  and the first error in row order is raised, as on one thread. No array comes
  back partly filled.
- **Memory.** A thread may hold up to one tile of bytes that it skips (a read
  of some channels). If the threads together could hold more than the output,
  the read stays on one thread.
- **Handles.** The writer lends its open files to its reader through a
  thread-local (#491). Handles cloned from one file share a position, but only
  the lending thread gets clones; the pool's threads open their own.

## Forked processes

`fork` copies rayon's pool without its threads, so work given to the pool in
the child is never done and the child waits for ever. Reads on threads would
have brought this to every reader; the writes of PR 650 already had it on
`main` (reproduced on `42135316`; `f3dbbcbe` is fine). Not in a release.
Table reads and writes now stay on the calling thread in a process forked
after the extension was loaded (`ms::forked`). The gridder and the gain solver
hang the same way, also in 0.7.0: #660.

## Checks

- [`tests/test_read_threads_637.py`](../../../tests/test_read_threads_637.py):
  DATA, WEIGHT_SPECTRUM and FLAG, three tilings, both byte orders; whole
  columns, ranges that start inside a tile, row lists, some channels, reads
  through the writer, interleaved hypercubes; cut and missing tile files give
  one thread's error on four threads; reads and writes in a forked child.
- 400 tables with one or two header bytes changed at random: the same array or
  error on one and on four threads, and the same array or kind of error as
  `main`'s reader. This run found the memory limit above: one header claimed
  2 GB tiles, and four threads each allocated one. In 13 of the 400 the
  process died, on `main` too: the header claims a size that cannot be
  allocated, or an index out of range. That is not changed here.
- The test files that use the table code: 1,593 passed, 113 skipped, 15
  expected failures. `tools/output_hash_gate.py` keeps every hash.
- Not run here: `core/`'s Rust tests and Windows (CI), the archive gates.

## Timing

[bench.py](bench.py), main's reader against this branch's, two alternating
rounds of five repeats, 20,160 rows x 1,024 channels x 4 correlations, file in
the page cache. Medians of the ten in seconds; all output in
[bench.log](bench.log). The arrays' SHA-256 are equal in every case.

| Case | main, 1 thread | new, 1 thread | main, 4 threads | new, 4 threads | CPU main / new, 4 threads | Array, peak memory rise main / new (MiB) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| DATA, tile (4, 1024, 32) | 0.197 | 0.195 | 0.196 | 0.074 | 0.195 / 0.263 | 630, 630 / 630 |
| DATA, tile (4, 64, 512) | 0.225 | 0.231 | 0.241 | 0.087 | 0.241 / 0.319 | 630, 630 / 630 |
| DATA, tile (4, 1024, 32), channels 100-611 | 0.149 | 0.162 | 0.142 | 0.056 | 0.141 / 0.202 | 315, 316 / 316 |
| FLAG, tile (4, 1024, 256) | 0.028 | 0.020 | 0.020 | 0.009 | 0.020 / 0.031 | 79, 80 / 80 |
| FLAG, tile (4, 64, 4096) | 0.036 | 0.034 | 0.034 | 0.018 | 0.033 / 0.051 | 79, 80 / 80 |

On one thread nothing changes beyond the scatter. The extra CPU time on four
threads was not looked into; the likely cause is that the threads share the
memory bandwidth.

## Expected on nash

An estimate, not a measurement: R0s's selfcal spends about 56 s in the solve's
MS reads and 23 s in the apply's, of 1,505 s. At the ratio here that saves
about 50 s, 3 % of the run; with the writes about 5 %. To time: the R0s selfcal,
base against branch, page cache warm as in cpu-430.
