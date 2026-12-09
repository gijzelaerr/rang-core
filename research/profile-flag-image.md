# Full-size profile of flag, apply and image on UHF gate run D (#173, #146, #86)

2026-12-09. Engineering measurement, no science claim. One run per stage on a
copy of UHF gate run D's MS (`1752418159.ms`, 1,437,408 rows x 4,096 channels
x 4 correlations, 283 GB on disk), current main of that morning (5e28eafb).
Compact results: [results/profile-full/](results/profile-full/) (`flag.txt`,
`apply.txt`, `image.txt`, `summary.json`, made by `summarise.py` from the run
files in `runs/`; the chain's scripts in `scripts/`, D's configs in `cfg/`).
Run root `nash:~/rang-data/outputs/20261209-profile-full/`.

## Host, load and method

- Host nash (36 cores, 503 GB), **shared**: mean load1 20 (flag), 10 (apply)
  and 17 (image) from other agents' jobs. Each stage in its own heavy-lock
  hold, `nice -n 19 ionice -c3` (idle I/O class: other jobs' I/O goes first,
  so I/O waits here are upper bounds). Flag held 8 slots (`RAYON_NUM_THREADS=8`),
  apply and image 16. Page cache of the MS evicted before each stage
  (`fincore` 0 GB). Single runs; indicative, not release timings.
- Flag and image ran under py-spy (`--native --idle --threads --subprocesses`,
  25 Hz flag, 10 Hz image); apply ran without a profiler (it regenerated the
  1GC corrected data the image needs; its stage time and procmon are a
  by-product). `procmon.py` sampled CPU per thread, RSS and read/write bytes
  of the process tree every 10-15 s; GNU time gave the totals.
- py-spy overhead: on the pilot cut the spy arms ran 13.7 s against 17.8 s
  (flag) and 80.0 s against 79.2 s (image), i.e. within noise; at full size
  py-spy itself used 1,240 CPU-s (flag) and 688 CPU-s (image), subtracted from
  the core counts below. Full-size overhead on wall is not measured.
- **py-spy samples Python threads only.** The rayon workers of the Rust core
  are invisible to it: the main thread waiting on a rayon latch is the wall
  the parallel kernels take, and the split inside them comes from the stages'
  own timers (flag's per-group `core_seconds`, GeMClean's `seconds`,
  `run.seconds` and `multiscale.seconds`).
- I/O wait is taken as the main thread's off-CPU time outside the rayon waits
  (wall minus procmon CPU), not the share of `read` leaves: a `read` leaf also
  holds the page-cache copy and page faults, which are CPU.
- Disk ceiling: the `cp` of the MS that started the chain moved 303 GB in and
  303 GB out in 1,097 s, 276 MB/s each way at once.

## Per stage

| | flag | apply | image (GeMClean) |
| --- | ---: | ---: | ---: |
| wall | 8,644 s | 5,153 s | 4,774 s (GeMClean 4,724 s) |
| CPU (user + sys) | 38,998 s (36,303 + 2,694) | 6,167 s (3,772 + 2,396) | 51,559 s (48,486 + 3,073) |
| mean cores, py-spy excluded | 4.37 of 8 | 1.20 of 16 | 10.66 of 16 |
| peak RSS | 3.6 GB | 7.1 GB | 60.9 GB |
| read | 192.2 GB, 22 MB/s over the wall | 352.1 GB, 68 MB/s | 117.4 GB, 25 MB/s |
| written | 21.2 GB, 2.5 MB/s | 383.8 GB, 75 MB/s | 6.8 GB, 1.4 MB/s |
| minor page faults | 582 M | 679 M | 823 M |
| main-thread CPU | 2,380 s (sys 1,303) | 4,050 s (sys 2,097) | 1,282 s (sys 894) |
| worker CPU (Rust, rayon) | 35,377 s | 2,096 s | 49,526 s |
| Python + NumPy | 204 s wall (2.4 %), 0.5 % of CPU | not profiled | 0.07 % of main wall |
| I/O wait (main off-CPU outside rayon) | about 1,490 s (17 %) | at most about 1,100 s | about 0 s |

The minimum bytes: DATA is 188 GB (1,437,408 x 4,096 x 4 x 8 B); the
target field's CORRECTED_DATA 115 GB (878,850 rows); packed FLAG 2.9 GB per
pass. Flag's 192 GB and image's 117 GB are about one read of their
visibilities: neither stage has read amplification.

### Flag (8,644 s; strategy `firstpass_UHF.yaml`, 103 blocks in 10 groups, `memory_limit_gb` 8)

Main-thread wall by phase (py-spy, first matching frame):

| phase | share | seconds |
| --- | ---: | ---: |
| flag kernel `rang_core_flag_rows` on 8 rayon workers (groups' `core_seconds` sum 4,851 s; 35,377 CPU-s, 7.3 cores) | 56.4 % | 4,873 |
| MS read of DATA and FLAG per block (`read_rows` > `getcol_rows`) | 27.3 % | 2,363 |
| of which `read` syscalls (`ms.rs` `read_at`) | 13.9 % | 1,203 |
| of which zero-fill, alloc, realloc, copy (`read_at`'s `vec![0u8; n]`, `alloc_zeroed`, `realloc` in `read_rows`, `copy_pixels`) | 13.1 % | 1,131 |
| FLAG write per block (`putcol`: `runs` index lists 3.0 %, `put_bits`, B-tree lookups; flush, `fsync`, `rename` 1.1 %) | 7.0 % | 607 |
| flag version save before the write (read FLAG, write the version, read back, `_differs`) | 6.2 % | 534 |
| whole-FLAG hash and fractions after the strategy | 2.2 % | 189 |
| block planning and the rest | 0.9 % | 77 |

Top call paths (share of main-thread wall): kernel wait 55.1; `getcol_rows` >
`read_at` read syscall 13.9; `getcol_rows` > `read_rows` (`ms.rs:2183`)
memset 8.0; `getcol_rows` > `realloc` 2.6; `alloc_zeroed` 1.9; `putcol` >
`runs` (`ms_write.rs:4064`) 1.5 (FLAG) + 1.0 (version save); hash 0.8;
`Table.flush` > `write_sync` `fsync` 0.7. The read path reads 192 GB in
2,363 s (81 MB/s; 160 MB/s counting the syscalls alone) on one thread while
the 8 kernel threads idle; read, kernel and write never overlap. Flagged
fraction 0.148 -> 0.313. D's own flag stage (32 slots, 2026-11-29) took
4,890 s; 35,377 kernel CPU-s over 32 threads is about 1,100 s, so the serial
read and write path (about 3,770 s here) is most of D's flag wall too.

### Apply (5,153 s; 2 target groups, 6 and 7 tables, `parang`, new CORRECTED_DATA)

No profiler; procmon's timeline gives three phases:

| t (s) | cores | read / write | what (inferred) |
| --- | --- | --- | --- |
| 0-511 | 1.0, main only | 3.1 / 3.0 GB | flag version save: the bytes equal packed FLAG (2.94 GB); CPU-bound |
| 511-2,331 | 0.5-0.8, main only, no rayon pool yet | about 190 / 190 GB, 105 MB/s each way | `ensure_column(init="data")`: CORRECTED_DATA pre-filled with DATA before the tables |
| 2,331-5,153 | 1.2-1.7 (main 0.8-0.9) | 157 / 192 GB | the two apply passes, 16 rayon threads at 0.74 cores on average |

The profiled commit 5e28eafb still had the pre-fill; **main has dropped it
since (#85, 3f3615a4, `init="deferred"`)**, so about 1,820 s and 190 GB each
way of this run are already gone on main and are not counted as an
opportunity below. What remains: the version save (about 500 s, as in flag),
a main thread busy 79 % of the wall with half of its CPU in the kernel (sys
2,097 s, 679 M page faults: buffer churn, not disk), and, on main, a fresh
column whose first pass writes DATA's values into the 441,378 calibrator
rows that the second pass rewrites (derived from `applycal.py` on main:
about 58 GB read and 58 GB written twice). Python against Rust is not
measured; #86 asks for the profile on main.

### Image (GeMClean, 4,724 s; 6,144^2 x 3", 8 channels joined, multiscale, `-auto-mask 5`, 16 threads)

GeMClean's own timers:

| phase | seconds | share |
| --- | ---: | ---: |
| MS read (117 GB, 164 MB/s, about 1 core) | 714 | 15.1 % |
| weights | 78 | 1.7 % |
| PSFs and beams, 8 channels | 804 | 17.0 % |
| initial dirty | 107 | 2.3 % |
| minor loop | 1,185 | 25.1 % |
| of which `find_maxima` | 511 | 10.8 % |
| of which map convolutions / components / positions | 350 / 276 / 54 | 14.3 % |
| resync | 896 | 19.0 % |
| of which resync beam | 765 | 16.2 % |
| major cycles (5; grid and degrid) | 806 | 17.1 % |
| FITS write | 92 | 1.9 % |

469,525 components, 5 major cycles, stop Threshold; peak heap 60.9 GB of the
96 GiB limit. Main thread: 73.1 % waiting on rayon, 15.0 % zero-fill, alloc
and free (`realloc`, `read_column_slice`, `__rust_dealloc`, `degrid_images`),
7.7 % Rust compute, 4.1 % `read` syscalls; its CPU (1,282 s) equals its wall
outside the rayon waits (1,215 s), so the 714 s read is **CPU-bound on one
thread**, not disk-bound (the disk gave 276 MB/s each way during the copy).
During CLEAN the process used 11.7-14.6 of 16 cores. `find_maxima` here is
before #412 (masked `find_maxima` -14 % on S3, merged after 5e28eafb).

## Ranked opportunities

Seconds are for this run's settings (flag 8 threads, image 16) and are **not
additive**: overlapping flag's read with the kernel (1) and a cheaper read
(2) cover the same seconds. Issue numbers in the last column.

| # | opportunity | stage | expected saving | evidence | byte-identical | issue |
| ---: | --- | --- | ---: | --- | --- | --- |
| 1 | Overlap MS read, kernel and FLAG write across blocks (prefetch one block, async write) | flag | up to 2,900 s (read 2,363 + write 607 behind the 4,873 s kernel) | phase table; 8 workers idle during read and write | yes | #174 |
| 2 | Read into reused, uninitialised buffers: no `vec![0u8; n]` per tile in `read_at`, no `realloc`/`alloc_zeroed` growth in `read_rows`/`read_column_slice` | flag, image, apply | flag 700-1,100 s, image 300-500 s, apply part of its 2,097 s sys | flag read path 13.1 % zero-fill/alloc; image main 15.0 %; 582-823 M page faults per stage | yes | #439 |
| 3 | Grid the resync beam and the 2n PSFs on a 1.5n cyclic grid | image | about 600 s of 1,569 s | PSFs and beams 804 s, resync beam 765 s | no (tolerance) | #130 |
| 4 | Save a flag version with one read of the MS's FLAG, not two | flag, apply (every flag-writing stage) | about 250 s per stage of 500-534 s | flag 534 s; apply 0-511 s at 1 core moving 2.94 GB | yes | #249 |
| 5 | Read the MS with several threads in GeMClean (decode and channel averaging off the main thread) | image | 300-450 s of 714 s | 164 MB/s on 1 core, main off-CPU about 0 | yes | #440 |
| 6 | Apply every target group in one pass over the MS | apply | about 500 s (58 GB read + 58 GB written once instead of twice; derived) | two `applycal` passes over all chunks; fresh column filled in pass 1 | yes | #441 |
| 7 | `putcol` of FLAG without per-run index lists and B-tree lookups per run | flag, every FLAG write | about 250 s of 607 s | `runs` 3.0 %, `put_bits` and B-tree 1 % of flag wall | yes | #442 |
| 8 | Flag kernel: SIMD SumThreshold and box filters | flag | kernel is 91 % of the stage's CPU (35,377 s) | groups' `core_seconds` 4,851 s at 7.3 of 8 cores | yes | #179 |
| 9 | `find_maxima` | image | part of 511 s (10.8 %) | multiscale timers; #412 already took 14 % masked | yes | #155 |
| 10 | Fold the whole-FLAG hash read-back into the block writes | flag | about 150 of 189 s | phase table | yes | #177 |
| 11 | `RANG_PROFILE`: per-stage profiling as part of any run | all | enabler | this run needed hand-made wrappers; py-spy cannot see rayon workers | n/a | #443 |

Not opportunities: read amplification (none in flag or image); the apply
pre-fill (fixed on main by #85); the flag stage's `fsync` (0.7 %, #247 keeps
the measurement); Python in flag and image (under 2.4 % of wall).

## Checks and provenance

- Commit 5e28eafb, extension sha256 `97cc252d...` (receipts in
  `runs/*/`); venv `nash:~/Build/tmp/20261209-profile-full/venv`.
- rc 0 for all three stages; flag 07:40-10:04Z, apply 10:47-12:13Z, image
  12:28-13:47Z (`runs/chain.out`, `runs/*/notes.txt`).
- Flag restored D's pre-flag version `rang_flag_20261127T155237Z` first;
  apply restored `rang_apply_20261128T035447Z` and used D's calibrate tables;
  image restored `rang_selfcal_20261128T123304Z` and imaged CORRECTED_DATA.
- Flag's FLAG sha256 `5d569b6a...`; the image's FITS hashes are in
  `runs/image-spy/image-summary.json`.
- Timings rows in [tool-timings.md](tool-timings.md).

## For the coordinator

- Labels: the repository has no `area: flag` or `area: apply`; issues use
  `area: flagging`, `area: imaging`, and `area: calibration` + `area: io` for
  apply (as #86).
- #173 and #146 (the profiles) are answered by this note and can close on
  merge; #86 stays open for an apply profile on main (the pre-fill is gone).
- #173, #146, #86, #174, #249, #130, #155, #177 and #179 got the numbers as
  comments; #174, #249, #155, #177 and #179 are on v0.9.0. New issues on
  v0.7.0: #439, #440, #441, #442, #443. Moving #174 (largest single saving) and #249 to
  v0.7.0 is the coordinator's call.
- The 283 GB MS copy on nash was deleted after the push; the small logs and
  profiles stay in the run root until merge.
