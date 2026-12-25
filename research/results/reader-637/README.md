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
output, except the last, which takes what is left; a rayon thread reads it with its own file handle into its own part of
the output (`read_piece`, the old loop). Smaller reads, one thread, rows out
of order (`read_cached`) and the other storage managers are as before; a small
read does not start rayon's threads.

- **At most four threads.** The copies share the memory bandwidth. Codex timed
  the first version on glacier (Windows, warm cache, 630 MiB of DATA): 76 ms on
  4 threads and 77 ms on 16, with 279 and 545 ms of CPU.
- **Errors.** Every piece's result is checked before the array is returned,
  and the first error in row order is raised, as on one thread. No array comes
  back partly filled. If a row's hypercube is damaged (missing, another cell
  shape, a tile of no size, no file), the read stays on one thread, which meets
  the rows in order.
- **Memory.** Between two pieces of a tile the reader reads the bytes it does
  not need into a scratch buffer. It now starts another read after 4 MiB of
  those, so the buffer stays small whatever tile a header claims; and a tile of
  more than 4 MiB is allocated only if the file is long enough. `main` had both faults.
- **Handles.** The writer lends its open files to its reader through a
  thread-local (#491). Handles cloned from one file share a position, but only
  the lending thread gets clones; the pool's threads open their own.
- **Forked processes** read on one thread
  ([writer-637](../writer-637/README.md)).

## Review (Codex, 2026-12-25)

The first version (`6f398a75`) had two serious faults, a smaller one and a
test that tested something else. All were real; the new tests fail on it.

- A damaged later hypercube panicked before an earlier row's error was raised.
- A header that claims 8 GiB tiles made one small read take 128 MiB of scratch.
- A read of one row started rayon's threads.
- The test of a missing file failed on the cell shape before the file.

The second review (of `8bc3cd13`) found these four fixed and four more:

- The test with a claimed tile of 8 GiB made a file of 3.75 TiB, which is
  sparse on Linux but not on NTFS, where it took 31 GB before it was stopped.
  The test now has such a file only where the file system keeps it sparse.
- The output was allocated before the first hypercube was looked at (562 MiB
  for a table with tiles of no size). A missing hypercube or one with such
  tiles is now an error before that.
- The length check came before the seek only if the buffer had to grow, so the
  error of an impossible offset depended on the thread. The seek comes first.
- This note said that every piece has at least 4 MiB; the last can have less.

Codex measured 66 instead of 132 ms on 4 threads, and 242 instead of 137 ms of
CPU (glacier, Windows, 630 MiB of DATA, warm cache, 14 runs each, indicative):
more extra CPU than in the container below.

## Checks

- [`tests/test_read_threads_637.py`](../../../tests/test_read_threads_637.py):
  DATA, WEIGHT_SPECTRUM and FLAG, three tilings, both byte orders; whole
  columns, ranges that start inside a tile, row lists, some channels, reads
  through the writer, interleaved hypercubes, pieces far apart in a tile;
  damaged tables give one thread's error on four threads; peak memory with a
  claimed tile of 8 GiB; no threads for a small read.
- 400 tables with one or two header bytes changed at random: the same array or
  error on one and on four threads, and the same array or kind of error as
  `main`'s reader, except that 4 tables that ended the process on `main` now
  raise an error. 9 still end it, as on `main`: the header claims an output too
  large to allocate, or an index out of range.
- The test files that use the table code: 1,603 passed, 113 skipped, 15
  expected failures. `tools/output_hash_gate.py` keeps every hash.
- Not run here: `core/`'s Rust tests and Windows (CI), the archive gates.

## Timing

[bench.py](bench.py), main's reader against this branch's, two alternating
rounds of five repeats, 20,160 rows x 1,024 channels x 4 correlations, file in
the page cache. Medians of the ten in seconds; all output in
[bench.log](bench.log). The arrays' SHA-256 are equal in every case.

| Case | main, 1 thread | new, 1 thread | main, 4 threads | new, 4 threads | CPU main / new, 4 threads | Array, peak memory rise main / new (MiB) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| DATA, tile (4, 1024, 32) | 0.206 | 0.210 | 0.204 | 0.077 | 0.204 / 0.270 | 630, 630 / 630 |
| DATA, tile (4, 64, 512) | 0.245 | 0.235 | 0.298 | 0.097 | 0.297 / 0.340 | 630, 630 / 630 |
| DATA, tile (4, 1024, 32), channels 100-611 | 0.154 | 0.146 | 0.147 | 0.052 | 0.147 / 0.180 | 315, 316 / 316 |
| FLAG, tile (4, 1024, 256) | 0.022 | 0.019 | 0.021 | 0.009 | 0.021 / 0.029 | 79, 80 / 80 |
| FLAG, tile (4, 64, 4096) | 0.036 | 0.035 | 0.042 | 0.018 | 0.042 / 0.043 | 79, 80 / 80 |

On one thread nothing changes beyond the scatter.

**Where the CPU time goes** (not acted on). The bytes are copied once, from
the page cache to the output. About half the cost is the output's fresh memory:
the kernel zeroes each page at its first use. A stand-in in Python
(`os.preadv` of 630 MiB in 1 MiB steps into anonymous memory, medians of six,
same container) took, on one thread, 0.32 s of CPU into fresh memory and 0.15 s
into memory used before; on four threads 0.60 and 0.22 s. So keeping the output buffer
from chunk to chunk could save more CPU than the threads cost. It changes who
owns the arrays that the reads return, so it needs its own proposal.

## Expected on nash

An estimate, not a measurement: R0s's selfcal spends about 56 s in the solve's
MS reads and 23 s in the apply's, of 1,505 s. At the ratio here that saves
about 50 s, 3 % of the run; with the writes about 5 %. To time: the R0s selfcal,
base against branch, page cache warm as in cpu-430.
