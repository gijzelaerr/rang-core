# reorder-one-pass (issue #465): `-reorder` reads the MS once for every polarisation

Engineering change (AGENTS.md, Claims): byte-identity and cut timings.
Branch `reorder-one-pass`. Code commits:

- `dc3a613f`: the one-pass read and the tests;
- `324c01d1`: smaller ranges with several polarisations, for memory, and a clippy fix.

The image runs and the final memory test used `324c01d1`. Base main is `564d0cc0`
(`origin/main` when the branch was cut). Follows #447
(`research/results/gemclean-reorder-par/`).

Host nash: shared 8 slots (`heavy_lock.py run --slots 8 --mem 24`), `-j 8`,
nice 19 / ionice -c3. The arms are interleaved, and other jobs were on the
host. These are **cut timings**, not full-size ones.

## Numbers

The case is #447's: dev-smoke's MS (a copy), field 3 (148,428 rows), DATA,
256 channels, 4 correlations, 1536² at 6", 2 joined channels,
`-niter 2000 -auto-threshold 3`, briggs -0.3, `-j 8` (`nash.sh img`).

`iquv`: `-pol IQUV -join-polarizations -reorder`.

| Run | `seconds.read` | GeMClean wall | process wall | peak RSS | FITS (51) vs main-1 |
| --- | ---: | ---: | ---: | ---: | --- |
| main-1 | 5.86 | 97.1 | 97.7 | 1.437 GB | reference |
| branch-1 | 4.48 | 94.9 | 95.4 | 1.454 GB | equal |
| main-2 | 5.67 | 96.2 | 96.5 | 1.434 GB | equal |
| branch-2 | 4.58 | 96.9 | 97.3 | 1.455 GB | equal |
| main-3 | 5.63 | 97.2 | 97.6 | 1.439 GB | equal |
| branch-3 | 4.80 | 96.1 | 96.5 | 1.444 GB | equal |

- **Read.** 5.63-5.86 s became 4.48-4.80 s (mean 5.72 to 4.62 s, -19 %).
  That is about 1.1 s, not the 4x that #447's note expected.
- **GeMClean wall.** 96.2-97.2 s on main, 94.9-96.9 s on the branch. The
  ranges overlap, so the change is within noise.
- **Peak RSS.** It rose by 5-21 MB (+0.4-1.5 %).
- **Bytes.** Every FITS file of every run equals main-1's.

`mf`: `-pol IQUV -reorder` without joined polarisations. MF weighting builds
one weight grid from all four polarisations. This is the replayed path
(section 1). One pair:

| Run | `seconds.read` | GeMClean wall | peak RSS | FITS (51) vs main-1 |
| --- | ---: | ---: | ---: | --- |
| main-1 | 7.13 | 101.7 | 1.478 GB | reference |
| branch-1 | 6.57 | 100.6 | 1.466 GB | equal |

`i`: `-pol I`. This path does not use `-reorder`; only `Former::chunk`'s
body moved into `chunk_pols`.

| Run | `seconds.read` | GeMClean wall | peak RSS | FITS (15) vs main-1 |
| --- | ---: | ---: | ---: | --- |
| main-1 | 1.25 | 28.98 | 1.842 GB | reference |
| branch-1 | 1.38 | 29.47 | 1.845 GB | equal |
| main-2 | 1.26 | 29.30 | 1.845 GB | equal |
| branch-2 | 1.33 | 29.56 | 1.841 GB | equal |
| main-3 | 1.28 | 29.21 | 1.846 GB | equal |
| branch-3 | 1.24 | 29.49 | 1.845 GB | equal |

- `-pol I` gives the same bytes.
- The read is the same within noise: 1.25-1.28 s on main, 1.24-1.38 s on the branch.
- The wall is 0.2-0.5 s longer on the branch in each pair (+1 %).
  - The read alone does not explain it: at most 0.13 s, and in pair 3 the branch's read is shorter.
  - Nothing after the read changed.
  - The difference is small against shared-host noise, but it shows in all three pairs and is not explained.

Peak RSS is `/usr/bin/time -v`'s maximum resident set. GeMClean wall is the
report's `seconds.wall`.

## 1. Design

**`input::read_ms_chunks_pols(path, sel, pols, sink)`** (`core/src/gemclean/input.rs`):

- Each range of rows is read once: masks, UVW, FLAG_ROW, the data column,
  the gains, FLAG and the weights.
- Every polarisation of `pols` is then formed from those buffers.
- The sink gets one `StokesI` per polarisation for each range, in row order.
- The waves are #447's: W ranges forming on the pool while the previous wave
  is sunk on the calling thread. W = 1 and an extension source read chunk by
  chunk.

**`Former::chunk_pols`** forms the polarisations:

- It reads and decodes the columns once, then runs the per-row cell loop once per polarisation.
- The cell code is unchanged: `stokes_cell` for I, `stokes::cell` otherwise.
- `Former::chunk` is now `chunk_pols` with one polarisation.
- `read_ms_chunks` is now `read_ms_chunks_pols` with one polarisation. Its
  ranges are the same as before, so `-reorder` with one source behaves as it
  did.

**Range size.** With several polarisations a range holds 1/npol of #447's
rows, and at least 256 (`REORDER_RANGE_ROWS`) when #447's range is longer.

- Formed at #447's length, four polarisations raised the memory test's
  `-reorder` peak heap on nash from 121.9 MB to 218.7 MB (commit `dc3a613f`),
  against a 227 MB bound.
- With 1/npol it is 58.9 MB (`324c01d1`).
- On dev-smoke at `-j 8` a range is 313 rows, against 1,250.

**`Reordered::read`** (`core/src/gemclean/cli.rs`) makes one call to it:

- Per range and polarisation it appends each output channel's cells to the
  temporary file.
- The file layout changed: the polarisations interleave per range. The
  offsets are recorded in `at[p][k]` as before, and `load` reads by them.
- It fills each weight grid in its old order: source by source, rows in order.
  - A grid with one source (`[0]` with joined polarisations, `[p]` with
    joined channels and no MF weighting) is filled from the pass.
  - A grid with several sources (MF weighting without joined polarisations:
    all four) gets its first source in the pass. The others are read back
    from the temporary file after the pass, in order: each range's weights
    are scattered back to `rows × nchan`.
  - Summing per-source grids afterwards would change the float order, so it
    is not done.
- The check that the polarisations share rows and uvw is gone: they come
  from the same range.

## 2. Byte-identity

- **New unit test `one_pass_of_every_polarisation_equals_a_read_of_each`.**
  - For I, Q, U and V, the one-pass sink's rows equal, bit for bit, a sink
    read of that polarisation alone.
  - Cases: chunks of 2, 5 and 1,000 rows; 1, 2 and 4 threads; default, 1, 2, 3 and 8 workers.
  - The range count is the same.
  - An error raised by the sink ends the read on its third call.
- **Existing tests pass.** `parallel_reorder_equals_the_serial_sink` and
  `parallel_chunks_equal_one_chunk_and_the_sink`, with the rest of
  `gemclean::input`.
- **New test `reorder_with_a_grid_of_every_polarisation_keeps_the_bytes`**
  (`core/tests/gemclean_memory.rs`).
  - Case: `-pol IQUV -channels-out 2 -join-channels`, `-reorder` against `-no-reorder`. All FITS files equal.
  - It covers the replay's code path, not its float order: the case's
    weights are 0 or 1, so their sums are exact in any order.
  - The float order is checked by the dev-smoke `mf` pair above, which has real weights.
- **Image runs.** Every FITS file equals main-1's in all 14 runs.

## 3. Memory

`cargo test --release --test gemclean_memory` passes on nash on both arms and
on Windows (`nash/memtest-*.log`). The case uses `-j 2`. Peak heap:

| | main `564d0cc0` | `dc3a613f` | `324c01d1` |
| --- | ---: | ---: | ---: |
| `-reorder` | 121,897,826 | 218,683,629 | 58,919,716 |
| `-no-reorder` | 404,006,491 | 404,006,478 | 410,646,107 |
| clean, `-reorder` / not | 24,175,119 / 95,802,552 | same | same |
| joined IQUV case | 87,813,530 | 87,813,517 | 87,813,530 |

- The bounds are unchanged: Linux 227,000,000, Windows 279,000,000.
- Windows, `324c01d1`: `-reorder` 58,920,171.
- `-no-reorder` varies between runs. That path is unchanged here.

## 4. For the coordinator

- **Shared code touched in `input.rs`** (the #464 branch `gemclean-mem-464` may meet these lines):
  - `read_ms_sink` lost its sink block. It now hands a sink to
    `read_pols_sink` at its top.
  - Its header uses three new helpers: `pol_form`, `weight_spectrum_of` and
    `chunk_step`. They are the same rules, moved.
  - `Former::chunk`'s body moved into `Former::chunk_pols`; `chunk` keeps its
    signature.
  - The `-no-reorder` read (`read_ms`: masks, `read_workers`, slots) is
    otherwise untouched.
- **What is left of the read (not measured).** The 4.5 s is no longer the MS
  read; `-pol I` reads and forms the band in 1.25 s.
  - Most of the rest is probably the sink on the calling thread. It copies
    each polarisation's cells into per-channel buffers and writes 1.8 GB to
    the temporary file (148,428 rows × 256 channels × 4 polarisations × 12 B),
    serially.
  - Forming the per-output-channel layout on the pool, and overlapping the
    writes, would be the next step. That needs a timing breakdown first.
- **Base.** Local `main` (`6c070ecd`, #457 merged) was ahead of `origin/main`
  when the branch was cut; the branch is on `564d0cc0`.

## 5. Files and run paths

- `nash.sh` has these phases:
  - `src` and `build`;
  - `img`: configurations `iquv`, `mf` and `i`, arms interleaved, FITS hashes against each configuration's main-1;
  - `memtest`.
- `nash/` holds:
  - the build logs, `img.log`, `img/summary.txt` and `memtest-{main,branch,branch2}.log`;
  - per run: `time.txt`, `fits.sha256`, `img-report.json` and `gemclean.log`.
- The arms are:
  - `main`: `564d0cc0`;
  - `branch`: `dc3a613f`, memory test only;
  - `branch2`: `324c01d1`, the image runs and the memory test.
- nash run root: `~/rang-data/outputs/20261210-reorder-one-pass`. It held the
  sources, targets, venvs, wheels, the 3.6 GB MS copy and `img/`. It was
  deleted after its receipts were collected here.

## 6. After merging main (2026-12-11, post hoc)

The branch was merged with `origin/main` twice: `b8d03d19` took `c872c33e`
(#464's `F32Cells`: `Former::chunk` reads DATA and WEIGHT_SPECTRUM as `f32`
from the column's bytes), and `4adfdf7f` took `517f1151` (#466, #455, #468;
of `core/` only `cal/average.rs`, no GeMClean code). The resolution keeps
both changes: `Former::chunk_pols` (#465) reads through `complex_f32` /
`float_cells` into `F32Cells` (#464), and `Former::chunk` calls it.

Host nash, shared 8 slots, `-j 8`, nice 19 / ionice -c3, arms interleaved,
main `c872c33e` against merge `b8d03d19`, 2 runs each (`nash-merge.sh`,
receipts in `nash-merge/`). Cut timings.

| configuration | read (s), main -> merge | GeMClean wall (s) | peak RSS (GB) | FITS vs main-1 |
| --- | --- | --- | --- | --- |
| IQUV joined, `-reorder` | 5.20 / 5.32 -> 4.86 / 4.32 | 96.6 / 97.0 -> 96.4 / 96.9 | 1.448 / 1.435 -> 1.453 / 1.452 | 51 equal, every run |
| `-pol I`, `-no-reorder` | 0.75 / 0.74 -> 0.77 / 0.80 | 28.8 / 29.4 -> 29.1 / 29.5 | 1.815 / 1.810 -> 1.814 / 1.815 | 15 equal, every run |
| IQUV not joined, `-reorder` | 7.17 / 14.35 -> 6.53 / 15.33 | 102.1 / 109.8 -> 100.1 / 112.1 | 1.481 / 1.480 -> 1.476 / 1.496 | 51 equal, every run |

- The second not-joined pair ran while the host was loaded (both arms about
  twice as slow to read); its read times say nothing about the change.
- `gemclean_memory` (peak heap, bytes):

| | main `c872c33e` (nash) | merge `b8d03d19` (nash) | merge `4adfdf7f` (Windows, glacier, shared 4) |
| --- | ---: | ---: | ---: |
| `-reorder` | 99,082,962 | 53,886,760 | 58,139,311 |
| `-no-reorder` | 353,966,047 | 353,966,047 | 356,063,002 |
| joined IQUV case | 76,864,878 | 76,864,878 | 77,913,257 |

  4 of 4 (main) and 5 of 5 (merge) pass. With #464, `-reorder` falls from
  58.9 MB (branch alone) to 53.9 MB; `-no-reorder` is #464's 354 MB.
- `cargo test --release --lib` in `core/` on `b8d03d19` (nash): 422 passed,
  3 ignored (`nash-merge/unit-merge.log`).
- `tools/check_all.py --quick` on `4adfdf7f` (nash): PASS in 1,992 s (core 423 passed, pytest 2,584 passed, gain-hash and output-hash gates PASS).
- Windows `4adfdf7f` log: `nash-merge/memtest-windows-4adfdf7f.log`.

### 6.1 Third merge: `d7ffd20f` takes `b9daa170` (2026-12-11)

`origin/main` had moved to `b9daa170` (#461: Bool tiled reads in
`core/src/ms.rs`, which GeMClean's FLAG read goes through; #484). The merge
touched no GeMClean code; the round above was repeated on it: main `b9daa170`
against merge `d7ffd20f`, same settings (`nash-merge-3.sh`, receipts in
`nash-merge-3/`, cut timings).

| configuration | read (s), main -> merge | GeMClean wall (s) | peak RSS (GB) | FITS vs main-1 |
| --- | --- | --- | --- | --- |
| IQUV joined, `-reorder` | 7.29 / 5.35 -> 4.50 / 4.39 | 98.5 / 95.9 -> 98.6 / 95.6 | 1.437 / 1.434 -> 1.445 / 1.456 | 51 equal, every run |
| `-pol I`, `-no-reorder` | 1.37 / 0.71 -> 0.92 / 0.70 | 29.6 / 28.8 -> 31.2 / 29.1 | 1.808 / 1.807 -> 1.807 / 1.816 | 15 equal, every run |
| IQUV not joined, `-reorder` | 7.27 / 6.99 -> 6.53 / 6.49 | 103.3 / 103.1 -> 102.6 / 101.6 | 1.483 / 1.486 -> 1.470 / 1.489 | 51 equal, every run |

`gemclean_memory` peak heap (bytes): main `b9daa170` `-reorder` 106,006,274,
`-no-reorder` 353,966,047 (4 of 4 pass); merge `d7ffd20f` 53,887,016 and
353,966,047 (5 of 5, nash); Windows (glacier, shared 4) 57,921,967 and
356,063,002 (5 of 5). Main's `-reorder` peak moved 99.1 -> 106.0 MB between
`c872c33e` and `b9daa170` (not this branch's change; not investigated).

`tools/check_all.py --quick` on `d7ffd20f` (nash): PASS in 1,962 s (core 426
passed, pytest 2,584 passed, gain-hash and output-hash gates PASS).

Both nash run roots (`~/rang-data/outputs/20261210-reorder-one-pass-2`,
`20261211-reorder-one-pass-3`) were deleted after these receipts were copied.
