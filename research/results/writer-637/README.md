<!-- SPDX-License-Identifier: MIT -->
# Tiled column writes without reading the tiles first (#637)

2026-12-25 · cloud container (4 cores, 15 GB, ext4), Linux · base
`f3dbbcbe`. Engineering change ([AGENTS.md](../../../AGENTS.md), Claims):
byte-identical files, timings on a small cut. **Every timing here is
indicative; the speed claim waits for nash.**

## Cause

On #430's R0s the selfcal's two applies take 96 s of a 1,505 s run, and the
wall does not fall from 4 to 16 threads
([cpu-attribution-430](../../cpu-attribution-430.md), 9.2 and 9.3). 77 % of
the main thread's time there is MS reads and writes. On one thread the two
applies use 131 CPU-s of 142 s, so the I/O is mostly CPU work (copies between
the page cache and memory), not waiting for the disk.

`TsmW::put_cells` read every tile from the file, copied the new cells over it
and wrote it back, on one thread. In a chunked write nearly every tile is
overwritten whole, so the read and one of the two copies did nothing.

## Change

`TsmW::put_tiles` (`core/src/ms_write.rs`) takes puts of 1 MiB or more:

- where a tile holds whole cells, the rows go from the caller's array straight
  to their place in the file: no read, no tile buffer;
- else (channels cut into tiles, booleans packed to bits) the tiles are
  assembled on rayon's threads, and a tile is read first only if the put does
  not give all of it.

The direct writes stay on one thread. Linux takes an inode lock for each
buffered write, so threads writing one file would mostly wait for each other
(not measured here).

Smaller puts, MultiFile tables (their log records casacore's order of tile
writes), TiledCellStMan and any put that `put_tiles` cannot place go through
`put_cells` as before, with the same errors. `put_tiles` skips the
tile cache's bookkeeping, which decides only the order of a MultiFile's log.

## Bytes

- [`tests/test_put_tiles_637.py`](../../../tests/test_put_tiles_637.py): the
  same values in one put and in puts below 1 MiB (the old path) give the same
  bytes in every `table.f*` file. Covered: DATA, WEIGHT_SPECTRUM and FLAG,
  three tilings, both byte orders, puts that start and end inside a tile, two
  columns in one tile, interleaved hypercubes, small puts pending before a
  large one, and a truncated file, which is still an error. One test reads
  `/proc/self/io` to check that full tiles are not read.
- `bench.py` below: the SHA-256 over the data files equals the base's in every
  case, at one and at four threads.

- `tools/output_hash_gate.py` keeps every hash of its cases, and the test files
  that touch an MS pass (1,670 passed, 142 skipped, 17 expected failures).
  `core/`'s Rust tests, Windows and the archive gates were not run here: CI
  runs the first two, the merge check the last.

## Review (Codex, 2026-12-25)

Codex's review of the first version (`bca10f5f`) found two defects and a loose
test; all three were real. The new tests fail on that version and pass now.

- **A failed write lost earlier values.** The pending tiles of earlier puts were
  taken out of the map before they were written, so one failed write dropped
  them all and a later flush succeeded without them. A tile now stays pending
  until its write succeeds. `main`'s flush and tile cache had the same defect
  (the flush case of the test fails on `f3dbbcbe` too) and use the same fix.
- **A damaged row map lost values.** With two rows of a put mapped to one place,
  the count of values given could reach a whole tile that was only partly
  covered, and the rest was zeroed. Such a put, and hypercubes that overlap in
  the file, now go to `put_cells`.
- **The no-read test allowed 5 %.** It now allows 4 KiB, a tenth of a tile.

The second review (of `0b6867cb`) found one more. It was real as well.

- **Two file entries for one file.** The overlap check goes by the index of a
  file entry, but the file's name comes from the entry's sequence number. A
  damaged header with one number in two entries passed the check, and threads
  wrote both hypercubes' tiles to the same places in any order. A table with
  such entries now goes to `put_cells`. The new test failed 7 times in 8 on
  `0b6867cb` with four threads, and passes there on one thread and on
  `f3dbbcbe`; with the fix it passed all 5 repeats on four threads.

## Forked processes (found after the merge)

`fork` copies rayon's pool without its threads, so work given to the pool in
the child is never done and the child waits for ever. After a large put in the
parent, a large put in a forked child hung on PR 650's code (`42135316`);
`f3dbbcbe` is fine, and no release has it. `put_tiles` now leaves a put to
`put_cells` in a process forked after the extension was loaded
(`ms::forked`). [`tests/test_fork_io_637.py`](../../../tests/test_fork_io_637.py)
hangs, and fails after a timeout, without that. Other kernels hang the same way,
also in 0.7.0: #660.

## Timing

Timed on `bca10f5f`; repeated on the reviewed version below the table.


[bench.py](bench.py), extension of `f3dbbcbe` against this branch's, two
alternating rounds of three repeats, 20,160 rows × 1,024 channels × 4
correlations (DATA 661 MB). Medians of the six in seconds; all output in
[bench.log](bench.log).

| Case | base, 1 thread | new, 1 thread | base, 4 threads | new, 4 threads | CPU base / new, 4 threads |
| --- | ---: | ---: | ---: | ---: | ---: |
| put DATA, tile (4, 1024, 32) | 0.400 | 0.112 | 0.375 | 0.114 | 0.374 / 0.113 |
| put DATA, tile (4, 64, 512) | 0.522 | 0.209 | 0.385 | 0.127 | 0.385 / 0.452 |
| put DATA, tile (4, 1024, 1) | 0.343 | 0.124 | 0.351 | 0.124 | 0.351 / 0.124 |
| put FLAG, tile (4, 1024, 256) | 0.011 | 0.008 | 0.010 | 0.004 | 0.010 / 0.011 |
| put FLAG, tile (4, 64, 4096) | 0.020 | 0.025 | 0.021 | 0.009 | 0.020 / 0.033 |
| selfcal apply | 0.927 | 0.799 | 0.690 | 0.560 | 1.068 / 0.932 |

The reviewed version, one round at four threads
([bench-reviewed.log](bench-reviewed.log)): the same times within the scatter
(apply 0.577 s, puts of DATA 0.10-0.12 s) and the same hashes.

The first put of each run goes into a new, empty file and is slower in both.
One thread on FLAG with channels cut into tiles is a few milliseconds slower;
the cause was not looked into.

## Expected on nash, and what is left

Estimates, not measurements. A round of R0s writes 14.4 GB of CORRECTED_DATA
and reads as much DATA. The base's read and put rates here split the 68 s of
apply I/O into about 23 s of reads and 45 s of writes. A put three times as
fast saves some 30 s, about 2 % of the run. That is below #637's 3 % bar on
its own; the other parts:

| Part (R0s, both rounds) | Now | Direction | State |
| --- | ---: | --- | --- |
| Apply: writes | about 45 s | this change | here |
| Apply: reads | about 23 s | read a column's tiles on several threads | [reader-637](../reader-637/README.md) |
| Solve: MS read | 56 s | the same | [reader-637](../reader-637/README.md) |
| Solver-flag pass | 22 s | not looked at; mostly parallel kernels already (serial-637) | open |
| Hashing | 27 s | [serial-637](../serial-637/README.md) | merged (PR 641) |

The reader prototype (`Tsm::read_ascending` in pieces of whole tiles, one
file handle per piece) gave the same arrays and took 0.049-0.068 s instead of
0.17-0.20 s for 655 MB on four threads. It waits for #645, which changes
`core/src/ms.rs` too. With both, the saving on R0s would be about 6 %.

Rejected: overlapping the apply's I/O with its kernel. R0s has three chunks a
round, and at 16 threads kernel and NumPy take 20 s of the 88 s, so the gain
is at most 1.3 % of the run; [serial-637](../serial-637/README.md) measured a small loss on
its cut.

## For the coordinator

- To time on nash: R0s selfcal, base against branch, with the apply's
  `wall_seconds` per round from the selfcal `summary.json`; page cache warm as
  in cpu-430.
- Hashes of the MS data files must be equal between the arms.
