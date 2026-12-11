# gemclean-mem-464 (issue #464): the `-no-reorder` peak heap of `gemclean_memory`

Engineering change (AGENTS.md, Claims): byte-identity and memory on the
test's case and a cut. Branch `gemclean-mem-464` from main `564d0cc0`.
Host nash, shared 8 slots (`heavy_lock.py run --slots 8 --mem 16`), nice 19,
ionice -c3; Windows on glacier under the lock (8 slots). Script copies:
`nash/bisect.sh`, `nash/arms.sh`, `nash/img.sh`; logs in `nash/`.

## 1. Bisect

`cargo test --release --test gemclean_memory -- --nocapture --test-threads 1`
at each merge on main's first-parent line, one run each (`nash/bisect.log`).
Peak heap of `reorder_keeps_the_bytes_and_lowers_the_peak_heap`, bytes:

| Commit | Merge | without `-reorder` | with `-reorder` |
| --- | --- | ---: | ---: |
| `0f134509` | reader-nozero (#439 record) | 307,410,578 | 189,324,405 |
| `d2f04078` | boxfilter-small (#448), just before #440 | 307,410,578 | 189,324,405 |
| `e6ae9305` | gemclean-read-par (#440) | 307,423,986 | **220,544,437** |
| `c866e816` | gpu-parity-weekly, just before #453 | 307,423,986 | 220,544,437 |
| `2813d0fc` | gemclean-read-floor (#453) | **413,215,234** | 220,544,437 |
| `564d0cc0` | main (after #447, #439 reader-reuse, #459) | 404,006,478 | 121,022,041 |

- **Without `-reorder`: #453.** The 0.1 MB step at #440 is noise-sized; the
  106 MB step is #453.
- **With `-reorder`: #440 raised it by 31 MB** (the sink path was rewritten
  into the chunk former, `out` resized per chunk); #447 lowered it to 121 MB.
  Not attributed further: #447's parallel ranges replaced that path at the
  test's `-j 2`, and the bound holds with 47 % room.
- Main measured twice: 404,006,478 (bisect) and 410,724,685 (`head` arm);
  the issue's 411,118,066 was at `2813d0fc`. The two chunks are formed at
  once, so where their transients overlap varies from run to run.

## 2. What holds the extra ~100 MB

`read_workers` (`core/src/gemclean/input.rs`, `fn read_workers`) chooses how
many chunks `read_ms` forms at once. The case has 24 antennas, 120 dumps, so
33,120 rows of 128 channels and 4 correlations: two chunks of `chunk_rows`
20,000 and 13,120 rows (82 MB and 54 MB of complex cells). The output is
33,120 × 128 × 12 = 51 MB, so the output rule gives 0 chunks, i.e. 1. #453's
floor, `min(4, 1 GiB / chunk)` = 4, clamped to the `-j 2` pool, gives 2: both
chunks are read and formed at once.

While a chunk is formed, `Former::chunk` (`input.rs`, `fn chunk`) held:

- the DATA column's bytes and their `f32` copy (`complex_f32`) at once,
  2 × 8 B per cell;
- FLAG's bytes and a clone (`bools`), 2 × 1 B;
- WEIGHT_SPECTRUM's bytes and their `f32` copy (`floats`), 2 × 4 B.

That is up to about 174 MB for the 20,000-row chunk and 114 MB for the
13,120-row one. One after the other, the read's peak was the larger; at once,
the second chunk's adds about 100 MB. **Check:** head with
`READ_FLOOR_WORKERS = 1` (throwaway arm `floor1`) gives 306,440,135 without
`-reorder`, the #439 value.

The extra is by design of #453 (on dev-smoke it took the image read from
3.87-4.40 s to 1.16-1.28 s for 0.11-0.24 GB more peak RSS). What was not by design is the copy.

## 3. Change

`Former::chunk` reads DATA (Complex) and WEIGHT_SPECTRUM as `f32` straight
from the column's bytes when they are aligned for `f32` (the drops below
show that path ran on both platforms' allocators), through a new `F32Cells`
(`input.rs`); misaligned bytes, a length not a multiple of four, and DComplex
still convert to a copy. The values are the bits `f32::from_ne_bytes` gave.
`bools` takes FLAG's bytes instead of cloning them. Gains (`apply_row_gains`)
correct the bytes in place as before. A chunk now holds about 1.6 times its
cells' bytes instead of 2.6 at the peak; `READ_CHUNK_FACTOR` stays 3 so that
the worker counts, and the read's speed, do not change. Both `read_ms` and
`-reorder`'s sink paths use `Former::chunk`.

New unit test `f32_cells_are_the_bits_of_the_bytes`.

## 4. Memory

`gemclean_memory`, 4 of 4 pass on every arm. Peak heap of the `-reorder`
test, bytes (one run per arm unless noted; `nash/arms.log`, Windows logs in
`windows/`):

| Arm | Host | without `-reorder` | with `-reorder` |
| --- | --- | ---: | ---: |
| main `564d0cc0` | nash | 404,006,478-410,724,685 (2 runs) | 121,022,041-121,023,044 |
| main, floor 1 (throwaway) | nash | 306,440,135 | 121,023,078 |
| **#464** | nash | **353,966,788** | **99,083,931** |
| #464, floor 1 (throwaway) | nash | 266,177,730 | 106,007,537 |
| main `564d0cc0` | Windows | 410,723,750 | 121,022,513 |
| **#464** | Windows | **356,063,002** | **110,940,801** |

- Without `-reorder`: -50 to -57 MB on nash, -55 MB on Windows. The rest of
  #453's rise (about 47 MB over 307 MB) is the second chunk's own arrays,
  held by design. With the floor at 1 the copy-free read would peak at
  266 MB, 41 MB under the #439 record.
- With `-reorder`: -22 MB on nash, -10 MB on Windows.
- Joined IQUV case (`joined_iquv_peak_heap_stays_under_the_frozen_bound`),
  Windows: 87,813,365 -> 77,913,257 (bound 122,000,000).
- The run without `-reorder` still exceeds `REORDER_BOUND_BYTES` (Linux
  227,000,000, Windows 279,000,000), so the case still separates. No bound
  changed; the numbers are in the test's comment.

## 5. Byte-identity on a cut

dev-smoke's MS (a copy), field 3 (148,428 of 298,809 rows), DATA, 256
channels, 1536² at 6", 2 joined channels, briggs -0.3, `-niter 2000
-auto-threshold 3`, `-j 8`; main's `gemclean` binary (`564d0cc0`) against
#464's, cargo-built, interleaved, two runs each (`nash/img.sh`,
`nash/img.log`, hashes in `nash/img/*/fits.sha256`). Cut timings, shared host.

| Run | read (s) | GeMClean wall (s) | peak RSS (kB) | FITS vs main-1 |
| --- | ---: | ---: | ---: | --- |
| IQUV joined, `-reorder`, main-1 | 5.73 | 98.2 | 1,415,936 | reference (51 files) |
| IQUV, #464-1 | 5.37 | 98.2 | 1,412,980 | equal |
| IQUV, main-2 | 5.89 | 99.5 | 1,400,928 | equal |
| IQUV, #464-2 | 5.19 | 94.9 | 1,403,704 | equal |
| Stokes I, `-no-reorder`, main-1 | 1.30 | 29.4 | 1,811,124 | reference (15 files) |
| Stokes I, #464-1 | 0.77 | 29.1 | 1,777,028 | equal |
| Stokes I, main-2 | 1.23 | 29.5 | 1,808,636 | equal |
| Stokes I, #464-2 | 0.71 | 28.2 | 1,772,068 | equal |

- Every FITS file of every run equals main-1's.
- The in-memory Stokes I read (dev-smoke's pipeline path, `read_ms` with
  #453's four workers) went from 1.23-1.30 s to 0.71-0.77 s: the copies were
  also time. Peak RSS -32 to -37 MB. The `-reorder` read: 5.73-5.89 ->
  5.19-5.37 s; its peak RSS is within run-to-run noise.
- `gemclean_memory`'s `-reorder` test also checks that `-reorder` and
  `-no-reorder` give the same FITS bytes; it passes on every arm.

## 6. Not done / for the coordinator

- The remaining +47 MB is #453's floor at work. To recover it as well, the
  in-memory read could form the floor's workers as sub-ranges of one chunk
  (as #447 does for `-reorder`) instead of whole chunks, so the rows in
  flight never exceed one chunk's. That changes the read's I/O pattern and
  needs a dev-smoke timing; proposed, not implemented here. It wants an
  issue (`kind:speed`/memory, `area:gemclean`).
- `READ_CHUNK_FACTOR` is now conservative (1.6 measured by construction
  against 3); lowering it would raise the worker count on mid-sized reads
  (dev-img-3k) and is a separate speed/memory trade.
