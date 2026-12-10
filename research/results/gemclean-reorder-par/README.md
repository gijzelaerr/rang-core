# gemclean-reorder-par (issue #447): parallel `-reorder` read, identity, cut timings

Engineering change (AGENTS.md, Claims): byte-identity and cut timings.
Branch `gemclean-reorder-par`, code commits `03ecc845` and `0c07334c`; the
second fixes only a clippy lint in a test helper, so the nash runs used
`03ecc845`. Base main is `2813d0fc`. Follows #440 and #453
(`research/results/gemclean-read-par/`, `research/results/gemclean-read-floor/`).
Host nash: shared 8 slots (`heavy_lock.py run --slots 8 --mem 24`), `-j 8`,
nice 19 / ionice -c3. Arms are interleaved and other jobs were on the host.
These are **cut timings**, not full-size ones.

## Numbers

A joined-polarisation image of dev-smoke's MS (`nash.sh img`): field 3
(ILTJ153010, 148,428 of 298,809 rows), DATA, 256 channels, 4 correlations,
`-pol IQUV -join-polarizations -reorder`, 1536² at 6", 2 joined channels,
`-niter 2000 -auto-threshold 3`, briggs -0.3. dev-smoke's pipeline images
Stokes I only, so they do not use `-reorder`; hence a direct GeMClean run on
a copy of the fixture's MS.

| Run | `seconds.read` | PSFs and beams | write | GeMClean wall | process wall | peak RSS | FITS (51 files) vs main-1 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| main-1 | 21.35 | 28.97 | 6.65 | 112.6 | 113.0 | 1.433 GB | reference |
| branch-1 | 5.48 | 28.76 | 6.60 | 95.8 | 96.3 | 1.444 GB | equal |
| main-2 | 22.01 | 28.99 | 6.59 | 113.2 | 113.5 | 1.433 GB | equal |
| branch-2 | 5.48 | 28.94 | 6.68 | 96.6 | 96.9 | 1.438 GB | equal |
| main-3 | 21.52 | 28.92 | 6.63 | 112.3 | 112.6 | 1.432 GB | equal |
| branch-3 | 5.40 | 28.48 | 6.58 | 95.3 | 95.6 | 1.438 GB | equal |

- The read (four Stokes reads of the MS, the weight grids and the temporary
  file) went from 21.35-22.01 s to 5.40-5.48 s (3.9-4.0x).
- GeMClean's wall went from 112.3-113.2 s to 95.3-96.6 s (-15 %).
- Peak RSS rose by 5-11 MB (+0.4-0.8 %).
- Every FITS file of every run equals main-1's (`fits.sha256`).

Peak RSS is `/usr/bin/time -v`'s maximum resident set. The process wall is
the time from start to exit; GeMClean's wall is the report's
`seconds.wall`.

## 1. Design

`input::read_ms_sink` (`core/src/gemclean/input.rs`), the sink path that
`read_ms_chunks` (`-reorder`) uses:

1. **Ranges.** W workers (`reorder_workers`) split the MS into ranges of
   `ceil(min(step, nrows) / 2W)` rows, where `step` is the serial loop's chunk
   (`chunk_rows`, at most about 256 MB of complex cells).
2. **Waves.** Ranges are formed in waves of W, each range on the pool by the
   unchanged `Former::chunk` code into its own buffers. A range with no
   selected row is skipped.
3. **Hand-over.** The calling thread hands wave k to the sink range by range
   in row order. Meanwhile wave k+1 forms on the pool (`rayon::in_place_scope`;
   the sink is not `Send`, so it stays on the calling thread). Nothing blocks
   inside a pool task.
4. **Memory.** At most two waves are alive at once: one being sunk, one
   being formed. That is 2W ranges, about one serial chunk's rows. The
   rows in flight therefore never exceed the serial loop's, and the
   `-reorder` bound needs no new budget.
5. **Errors.** The first error in row order ends the read after the rows
   before it reach the sink, as in the serial loop.
6. **W.** `clamp(span / 512, 1, threads)`, so a range has at least 256 rows
   (`REORDER_RANGE_ROWS`). Shorter ranges would decode the storage tiles at
   their edges more than once. With dev-smoke's 20,000-row chunks at `-j 8`,
   W is 8 and ranges are 1,250 rows.
7. **Unchanged.** The serial loop is kept as it was for W = 1 and for a
   source read through the extension (the GIL).

Byte-identity rests on two facts:

- the sink sees the same rows in the same order, only cut at other
  boundaries;
- what the sink does is row by row: `ImagingGrid::add` grids in row order,
  and the temporary file is appended and read back in order.

`core/src/ms.rs`, `core/src/ms_write.rs` and `python/rang/cal_chain.py` are
untouched.

## 2. Byte-identity

- **New unit test `parallel_reorder_equals_the_serial_sink`.** Chunks of 2,
  5 and 1,000 rows; 1, 2 and 4 threads; 2, 3, 4 and 8 forced workers. Every
  bit the sink receives equals the serial sink's. The test also asserts that
  the parallel path ran: more ranges are handed over than chunks. The
  default workers on a few-row chunk give the serial loop. An error raised
  by the sink ends the read on its third call, serial and parallel alike.
- **Other unit tests.** New `reorder_workers_follow_the_chunk_and_the_pool`.
  `parallel_chunks_equal_one_chunk_and_the_sink` passes; its helpers are
  shared with the new test.
- **Memory test.** `reorder_keeps_the_bytes_and_lowers_the_peak_heap`
  (`core/tests/gemclean_memory.rs`) passes on nash. `-reorder` and
  `-no-reorder` FITS are byte-identical.
- **Image runs.** All 51 FITS files are equal to main-1's in every run.

## 3. Memory

The brief quoted the `-reorder` bound as Linux 339 MB (measured 283 MB). That
is stale: since #439 it is 227,000,000 bytes (measured 189 MB after #439),
and Windows 279,000,000. Both bounds are unchanged here.

`cargo test --release --test gemclean_memory` on nash, 4 of 4 pass on both
arms (`nash/memtest-*.log`):

| | main `2813d0fc` | branch `03ecc845` |
| --- | ---: | ---: |
| `-reorder` peak heap | 220,544,437 | 123,467,329 |
| `-no-reorder` peak heap | 411,118,066 | 411,118,066 |
| clean peak, `-reorder` / not | 24,175,107 / 95,802,546 | same |
| joined IQUV case peak heap | 88,043,841 | 88,043,841 |

- **`-reorder`.** On main the peak is already within 3 % of its 227 MB
  bound. The branch peaks 97 MB lower, because a 20,000-row chunk is now
  formed as ranges of 5,000 rows (W = 2 at the test's `-j 2`) and the read's
  transient shrinks with them.
- **`-no-reorder`.** 411 MB on both arms, against 307 MB recorded after #439
  (`gemclean_memory.rs` comment). That path is untouched here, and main
  gives the same value, so the rise came with main between #439 and
  `2813d0fc`, probably #440/#453's parallel read. This test only requires
  it to exceed the `-reorder` bound.

dev-smoke IQUV peak RSS: 1.432-1.433 GB on main and 1.438-1.444 GB on the
branch.

## 4. For the coordinator

- `Reordered::read` (`core/src/gemclean/cli.rs`) reads the whole MS once per
  polarisation: four full reads for IQUV. A single read forming every
  polarisation from the same chunk would cut the read by about 4x again.
  This is a separate change and is not done here.
- The main arm's `-reorder` peak (220.5 MB) leaves 3 % under the Linux bound.

## 5. Files and run paths

- `nash.sh`: phases `src`, `build`, `img` (interleaved arms, FITS hashes
  against main-1) and `memtest`.
- `nash/`: `img.log`, `build.log`, `memtest-{main,branch}.log`,
  `img/summary.txt`, and per run `time.txt` (`/usr/bin/time -v`),
  `fits.sha256` and `img-report.json`.

nash run root: `~/rang-data/outputs/20261210-gemclean-reorder-par`
(`src-main` at `2813d0fc`, `src-branch` at `03ecc845`, targets, venvs,
wheels, the 3.6 GB dev-smoke MS copy, `img/`). Its receipts are collected
here, and it is safe to delete.
