# malloc-523: glibc malloc settings for the calibrate stage

Branch `malloc-523` from main e6ee1ab9, 2026-12-14, hosts nash
(measurements) and glacier (tests). Issue #523, from the one-run lead of
`research/results/asec-521/README.md` section 4 ("glibc malloc"). An
engineering change that must not alter results: byte-identity, cut timings,
no claim.

Status: **measured 2026-12-14: faster and byte-identical, but it breaks the
memory limit. Not mergeable as is.**

## Change

`python/rang/core_malloc.py`: `stage("calibrate")` sets `M_MMAP_MAX` 0 and
`M_TRIM_THRESHOLD` -1 through mallopt (Linux glibc only; elsewhere nothing),
restores glibc's defaults and calls `malloc_trim(0)` after the stage; the
secondary-block child follows the parent; `RANG_MALLOC=0` turns it off.
Worker processes for `data.processes` > 1 are not tuned and not measured.

## Measurement (nash, shared)

`drive.sh` / `nash.sh` here; run root `nash:~/rang-data/outputs/20261214-malloc-523/`
(removed after this note). Arms: `main` (e6ee1ab9), `branch` (this branch),
`env` (main with `MALLOC_MMAP_MAX_=0 MALLOC_TRIM_THRESHOLD_=68719476736`),
interleaved, each in its own 10-slot / 24 GB shared hold, nice 19, ionice -c3.
Peak RSS is the process tree's (`treerss.py`). Log: [drive.log](drive.log).

| Cut | Arm | calibrate wall (s) | CPU (s) | tree peak RSS (GB) | vs main-1 |
| --- | --- | --- | --- | --- | --- |
| dev-cal | main | 413.1, 419.3, 440.1 | 1650.0, 1636.4, 1636.9 | 5.10, 4.63, 5.09 | 0 differences |
| dev-cal | branch | 373.6, 328.9, 392.5 | 1478.9, 1458.5, 1459.6 | 7.96, 7.97, 7.95 | 0 differences |
| dev-cal | env | 511.8, 409.7 | 1483.6, 1493.2 | 7.97, 7.92 | 0 differences |
| dev-cal, `memory_limit_gb` 3 | main / branch | 425.7 / 364.0 | 2217.5 / 1987.2 | **2.27 / 4.02** | 0 differences |
| dev-smoke | main / branch / env | 97.9 / 95.9 / 92.9 (run 1) | 536 / 522 / – | calibrate 4.38 / 7.33 / 7.30 | branch: 2 (`summary.json` of image and selfcal only: paths; every FITS and table equal) |
| dev-smoke, one-process `rang-core run` | main / branch | 317.7 / 302.7 (whole run) | 1775 / 1747 | 4.92 / 7.26 | 0 differences |

- **Speed:** dev-cal calibrate mean 424.2 -> 365.0 s (-14 %), ranges apart
  (slowest branch 392.5 < fastest main 413.1); CPU -11 %. The env arm's
  walls are spoiled by I/O wait (168.7 s and 90.4 s against 39.8 s), its
  CPU matches the branch's.
- **Identity:** every table, FLAG and column equal in all dev-cal runs.
- **Memory: fails.** Tree peak RSS rises 4.6-5.1 -> 8.0 GB at the default
  limit, and at `data.memory_limit_gb: 3` from 2.27 GB (inside the limit) to
  4.02 GB (34 % over it). Freed blocks stay resident, so the chunk budget no
  longer bounds the process. The change cannot merge until the budget holds:
  for example a finite trim threshold tied to the limit, `malloc_trim` at
  chunk boundaries, or the settings only when the limit leaves room, then
  dev-cal at 3 GB re-read.

Cut timings on a shared host, not exclusive.
## The budget (2026-12-14, cloud thread, after the nash reading)

`core_malloc.stage(name, limit_bytes=...)`: `core_pipeline.execute` passes
`data.memory_limit_gb` as `core_chunks.budget` reads it (`auto` resolved; the
default limit where it cannot be read). With it, `tune` starts a watchdog
thread that every 0.1 s sums the resident sets of the process tree (the
stage's process and its descendants, `/proc/<pid>/task/*/children`) and calls
`malloc_trim(0)` when the sum passes 0.9 of the limit; a trim that leaves the
tree above (live data, not free pages) backs off 2 s. The calibrate block
child gets the parent's limit and tree root through `core_malloc.inherit()`
and runs its own watchdog on the same tree. `restore` stops the watchdog.

Below the target the freed pages stay for reuse, so the gain should hold
where the limit leaves room; near it the process pays page faults again, as
with glibc's defaults. The tree can pass the target between two samples by
what it allocates in 0.1 s.

Checked in the cloud container only (tests/test_malloc_523.py): a process
that frees blocks under small pinned arrays, so that freed pages pile up,
stays within 20 MiB of a limit 130 MiB over its base (1-3 trims), where
glibc's defaults peak 20 MiB lower. **To re-measure on nash**: dev-cal at the
default limit and at `memory_limit_gb: 3`, tree peak RSS and calibrate wall
against main, as in the table above.
