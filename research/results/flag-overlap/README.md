# Flag stage: reads and writes overlapped with the kernel (#174), one FLAG read per version save (#249)

2026-12-09. Engineering change, no science claim: the outputs are meant to be
byte-identical to main's, and they are. All timings are **cut timings** on
the dev fixtures. They were taken on nash (36 cores, shared, load 8-17 from
other jobs), with each run in its own shared heavy-lock hold at
`nice -n 19 ionice -c3` and `--threads 8` (`RAYON_NUM_THREADS=8`). Main was
booked at 8 slots and the branch at 9, because its main thread now reads and
writes while the 8 kernel threads run. Base main is 98172f21. The branch is
`flag-overlap`, with no Rust change, so both arms run the same extension
source. Run root: `nash:~/rang-data/outputs/20261209-flag-overlap/`. The
scripts are in this directory and the compact records in `runs/`.

## Design

- `core_tasks._run_flag` is now two halves. `_read_flag` reads the block's
  DATA and FLAG through the stage's session. `_flag_kernel` holds the model
  subtraction, `flag_rows`, the OR and the counts, and reads no MS. The pool,
  spool and Dask executors still run the composition, as before.
- The inline executor (`data.processes: 1`, the default) runs those blocks
  through `_map_overlapped`. Block i's kernel runs on one worker thread. The
  kernel releases the GIL, because `flag_rows` detaches. Meanwhile the main
  thread yields partial i-1 so the caller can write it, then reads block i+1.
  - All MS access stays on the main thread. The core's `MsWriter` and
    `MsTable` are `unsendable` pyclasses, and a second reader would drop the
    write lock. The order of the FLAG writes is the plan order, as before.
  - At most three blocks are held at once: one in the kernel, one read ahead
    and one partial being written.
  - A failed read is held and raised in its turn, after the partials before
    it, as in the serial loop.
  - The worker is joined before the stage moves on, also on error paths.
- Overlap is used only when the blocks' rows are disjoint, so a read-ahead of
  block i+1 before the write of block i reads the same bytes. The flag plan's
  groups and baseline blocks always are disjoint. It is also skipped when a
  `core_profile` is open, because its timers are not thread-safe.
- `Executor(overlap=False)` gives the serial loop. The tests compare the two.
- `flagversions.save` (#249):
  - It reads each chunk of the MS's FLAG once, through one reader. Before, it
    opened a reader per chunk and read every chunk again in the read-back
    comparison.
  - The read-back after the version table is closed now compares the
    version's chunks with SHA-256 digests of the packed bits written.
  - It still runs before the rename and the list line.
  - Packing first makes the digest about 5 times faster than hashing bool
    bytes: 1.65 against 0.33 GB/s on nash, which has no SHA extensions.
  - The version table's bytes are unchanged.

## Identity evidence

| check | result |
| --- | --- |
| quick check (glacier): gain-hash gate, output-hash gate (A1 small, generate to selfcal), pytest on the touched files, metamorphic | PASS (`outputs/check/20261209T153046Z-quick.log`) |
| `dev_bench.py dev-smoke` (flag, calibrate, apply, image, selfcal), main vs branch | every MS column, flag version, table and FITS equal. `image/summary.json` and `selfcal/summary.json` differ only in the venv's interpreter path and `gemclean_sha256`, the hash of the extension binary. The two arms built the same Rust source in two checkouts. A full diff of dev_bench's `_stable` view of both files, with the venv path normalised, leaves only `gemclean_sha256` |
| `dev_bench.py dev-smoke --stages flag`, two pairs | `differences: []` both |
| `dev_bench.py dev-cal` (calibrate: two flag-version saves through #249's path) | `differences: []` |
| `dev_bench.py dev-cal --stages flag` (14 blocks), two pairs | `differences: []` (run 2 compared with run 1's main) |
| flag determinism: branch at 1 and 16 threads against the branch at 8 (dev-smoke flag) | `differences: []` both, so FLAG equals main's at 1, 8 and 16 threads |
| unit tests | `test_an_overlapped_flag_map_writes_the_serial_flags` (FLAG and every partial equal to the serial loop's), `test_an_overlapped_map_raises_a_failed_read_in_its_turn`, `test_overlap_needs_disjoint_rows_and_a_source`, `test_a_version_save_reads_the_ms_flag_once` (one read per chunk; a corrupted read-back is still refused) |

## Timings (cut timings, nash shared)

Phase seconds come from `phase_timer.py`, which wraps the same functions in
both arms: `core_chunks.read_rows`, `core_flag.flag_rows`,
`core_chunks.write_rows` and `flagversions.save`. On the branch the kernel
runs on a worker thread while the reads and writes run, so the phases
overlap and do not sum to the wall time.

**dev-cal flag** (the dev-cal MS, 1,024 channels, every calibrator scan,
flagged with D's strategy. 14 blocks in 8 groups. The MS's page cache was
dropped before the stage, as in the full-size profile):

| arm | run | stage wall | kernel | read | write | version saves (2) | peak RSS |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| main | 1 | 711.3 | 440.3 | 81.5 | 35.6 | 110.6 | 3.19 GB |
| main | 2 | 745.0 | 450.5 | 97.0 | 34.6 | 122.0 | 3.19 GB |
| branch | 1 | 610.4 | 455.8 | 94.3 | 45.8 | 99.1 | 5.15 GB |
| branch | 2 | 603.0 | 444.9 | 81.9 | 41.0 | 99.7 | 5.15 GB |

The stage took 711-745 s on main and 603-610 s on the branch: -121 s on
the means, or -17 %. Of that, about 100 s is read and write hidden behind the
kernel. Main's stage is kernel + read + write + saves + about 40 s of the
rest (hash read-back, planning). On the branch it is kernel + saves + about
50 s. The version saves fell by 11-22 s (#249).

**dev-smoke flag** (256 channels, 5 blocks, MS in page cache after the copy):

| arm | run | stage wall | kernel | read | write | version saves (2) | peak RSS |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| main | chain | 111.0 | 71.7 | 7.9 | 4.8 | 18.4 | 2.10 GB |
| main | 1 | 128.5 | 72.6 | 7.5 | 13.9 | 19.0 | 2.10 GB |
| main | 2 | 121.3 | 72.0 | 7.2 | 5.7 | 29.4 | 2.10 GB |
| branch | chain | 109.9 | 79.9 | 7.3 | 5.5 | 20.1 | 2.44 GB |
| branch | 1 | 114.3 | 79.1 | 7.4 | 4.3 | 26.4 | 2.44 GB |
| branch | 2 | 104.2 | 76.2 | 7.3 | 4.2 | 19.3 | 2.44 GB |
| branch, 16 threads | - | 64.1 | 38.4 | 8.3 | 4.7 | 16.9 | 2.45 GB |
| branch, 1 thread | - | 577.4 | 550.3 | 7.0 | 4.9 | 16.9 | 2.44 GB |

- The dev-smoke cut is kernel-bound. It reads from page cache, so only about
  12 s of read and write can hide, and the first read and the last write
  never can. Its version saves vary from 17 to 29 s with disk flush and
  fsync on the shared host, which hides #249 there.
- The kernel's own seconds rise 5-10 % on the branch (76-80 against
  72-73 s). Its 8 threads now share the host with the main thread's reads
  and writes.

**Version save alone** (`save_bench.py`, a dev-smoke copy, chunk 65,536
rows, page cache warm, 1 slot; two runs each): 10.83, 8.83 s on main against
9.38, 8.84 s on the branch. MS and version reads fell from 2.49-2.51 s to
1.63-1.65 s (-35 %); the digests cost 0.32 s; `put`, `ms_create_table`,
flush and fsync (6-7 s) are unchanged and dominate at this size. On dev-cal's
calibrate the two saves took 112.8 s on main and 97.3 s on the branch.

## Memory

Peak RSS rises by about one block's DATA and FLAG, the block read ahead. It
was 2.10 to 2.44 GB on dev-smoke and 3.19 to 5.15 GB on dev-cal (+1.96 GB; dev-cal's blocks are larger). That is under the
8 GB `memory_limit_gb` the blocks are planned for, because `CELL_BYTES["flag"]`
(32 B per cell) already left room. The plan, and so the block sizes and
`chunking` in `summary.json`, is unchanged. At D's full size, where the
profile measured a 3.6 GB peak under the same 8 GB limit, expect about
+2 GB.

## For the coordinator

- At full size the profile's 2,363 s read and 607 s write can now hide behind
  the 4,873 s kernel, apart from the first read and the last write. #439,
  the cheaper read, makes the remaining main-thread time shorter still.
- A full-size timing belongs to the next release gate. Expect the kernel's
  own seconds to grow a little, as on the cuts.
- On nash only the run root's small logs remain (27 MB, images and MS copies removed); worktrees, venvs and the `savebench` copy are deleted.
