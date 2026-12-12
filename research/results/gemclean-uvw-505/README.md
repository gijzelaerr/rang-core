# gemclean-uvw-505 (issue #505): dead uvw copies in the single-channel and non-reorder polarisation builds

Engineering change (AGENTS.md, Claims): byte-identity and peak memory on a
cut. Branch `gemclean-uvw-505` from origin/main `e714dd88` (#504 merged).
Host glacier (nash unreachable), cut timings. Scripts, logs and records in
`glacier/`.

## Decision rule (written after the probe, before the timed runs)

Probe: one `-memory-report` run per arm and mode (2026-12-12 05:00, one
exclusive `heavy_lock.py run` hold, `glacier/probe-memrep.jsonl`): every FITS
of the branch equals main's (5 single-channel Stokes I, 51 IQUV, 15 joined
Stokes I); `measurement: uvw` held at the end 0.044 -> 0.000 GB (single
channel) and 0.348 -> 0.000 GB (IQUV `-no-reorder`, 8 entries); the
peak phases' heap single channel 1.535 -> 1.492 GB (residual: predict), IQUV
2.539 -> 2.191 GB (group of 1: clean); joined Stokes I equal.

Adopt if every FITS of every timed run equals main-1's per mode, the peak-RSS
ranges of the arms do not overlap for the single-channel and IQUV
`-no-reorder` modes (expected about -44 MB and -340 MB), and the joined
Stokes I control overlaps. A mode whose ranges overlap is a null for that
mode, recorded as such.

## 1. The dead copies, in the code (branch lines)

- Single-channel build (`deconvolve`): the measurement is compacted at
  `core/src/gemclean/cli.rs:1290-1294`. Every later reader goes through the
  plan: `Started` residuals, `residual_grid_bytes` (the plan's,
  `measure.rs:126`), `memory()`. The readers of `GridMeasurement::uvw`
  (`band_columns` `measure.rs:540`, `psf_image_held` `:575`,
  `same_rows_and_weights` `:233`, `prepare`, the unplanned `image` and
  `predict_into`) are called before compaction or refuse a compacted
  measurement (`dense()`, `:265`). The stop bound keeps its own clone
  (`keep`, `cli.rs:1206`). Change: `grid.drop_uvw()` after compaction
  (`cli.rs:1297`); with `-no-plan-reuse` nothing is compacted and
  `drop_uvw` (`measure.rs:391`, guarded by `vis.sorted()`) keeps it.
- Polarisation build without `-reorder` (`PolBuild::add`): the drop at the
  channel's last polarisation was guarded by `self.vis_file.is_some()`
  (`cli.rs:3960` on main). The guard was not needed: the row coordinates are
  compared (`same_rows_and_weights`, through `earlier[k]`, `cli.rs:3869`)
  only while channel k is being built, and both orders build entries
  polarisation by polarisation (`for p in 0..npol` / `for (k, group)`,
  `cli.rs:4569`/`4585`), so `p + 1 == npol` is channel k's last entry. Change:
  the guard is now `p + 1 == npol` alone (`cli.rs:3966`), so without
  `-reorder` all eight IQUV entries free their uvw, as under `-reorder`.

## 2. Measurement

Fixture as #504: stop28's `h5.ms` (simulated, 1,814,400 rows, 8 channels,
14.5 M visibilities), copied read-only from
`D:\rang\outputs\stop28-20261116\data` to
`~/Build/tmp/20261212-gemclean-uvw-505` (nothing written under D:, the copy
removed afterwards). `-size 2048 2048 -scale 1.5asec -weight briggs 0.5
-niter 2000 -mgain 0.9 -auto-threshold 3 -data-column DATA
-no-update-model-required -j 8`, with modes `i1` (`-pol I -no-reorder`, one
channel: the single-channel build), `iquv` (`-channels-out 2 -join-channels
-pol IQUV -join-polarizations -no-reorder`) and `ij` (`-channels-out 2
-join-channels -pol I -no-reorder`, #504's control). Arms main (`e714dd88`)
and branch, interleaved, 3 runs each, then one `-memory-report` run each, in
one exclusive `heavy_lock.py run` hold, 2026-12-12 05:00:59 to 05:05:53
(294 s; `glacier/run.py`, `img.jsonl`, `memrep.jsonl`, `runs.log`,
`binaries.sha256`, `memrep-*-memory-report.log`). Peak RSS is the process's
`PeakWorkingSetSize` after exit. Cut timings on glacier, not full-size.

| Mode | Arm | FITS vs main-1 | peak RSS (MB, 3 runs) | wall (s, runs) |
| --- | --- | --- | --- | --- |
| single channel I | main | 5 equal x3 | 1,477.9-1,478.8 | 4.49, 4.60, 4.60 |
| single channel I | **branch** | 5 equal x3 | **1,436.1-1,436.8** | 4.57, 4.49, 5.25 |
| IQUV `-no-reorder` | main | 51 equal x3 | 2,252.7-2,253.7 | 23.78, 23.69, 25.84 |
| IQUV `-no-reorder` | **branch** | 51 equal x3 | **1,921.2-1,922.4** | 23.76, 23.59, 23.89 |
| joined I (control) | main | 15 equal x3 | 1,583.3-1,583.9 | 7.24, 7.28, 7.66 |
| joined I (control) | branch | 15 equal x3 | 1,583.9-1,585.7 | 7.35, 7.24, 7.30 |

Heap by `-memory-report` (one run per arm; FITS equal too):

| Mode | Arm | run peak (phase) | `measurement: uvw` at the end |
| --- | --- | --- | ---: |
| single channel I | main | 1.535 GB (residual: predict) | 0.044 GB |
| single channel I | branch | **1.492 GB** (residual: predict) | 0.000 |
| IQUV `-no-reorder` | main | 2.539 GB (group of 1: clean) | 0.348 GB (8 entries) |
| IQUV `-no-reorder` | branch | **2.191 GB** (group of 1: clean) | 0.000 |
| joined I | main / branch | 1.649 / 1.649 GB (channel 1: psf and beam) | 0 / 0 |

- Every FITS of every run equals main-1's per mode (5, 51, 15 files; 24
  runs, plus the 6 probe runs).
- Single channel: peak RSS 1,478.3 -> 1,436.4 MB (means; -41.9 MB, -2.8 %),
  ranges apart; the major cycle's heap -0.043 GB (one uvw block). Wall
  4.56 / 4.77 s; one branch run at 5.25 s, the other two 4.49-4.57 s: within
  run-to-run spread.
- IQUV `-no-reorder`: peak RSS 2,253.1 -> 1,921.7 MB (means; -331.4 MB,
  -14.7 %), ranges apart; every phase after entry 7 falls 0.348 GB (eight
  uvw blocks of 43,545,600 B), entry 7's PSF phase 1.919 -> 1.745 GB
  (channel 0's four freed at entry 3). Wall 24.44 / 23.75 s (main's third
  run 25.84 s); no slowdown.
- Joined Stokes I: unchanged as expected (ranges 0.6 MB apart, within noise;
  heap phases equal; #504 already frees its uvw).

Decision rule met for both changed modes: adopt.

## 3. PSF pass `Baselines` copy (goal 2): not done

The 2n PSF pass (`psf_image_held`, `measure.rs:575` ->
`wgridder::vis2dirty_multi_held`, `core/src/wgridder.rs:2501`) builds its own
`Baselines` (`wgridder.rs:548`, the flipped and recentred uvw, one
43.5 MB block here) beside the measurement's uvw. `Baselines` depends only on
the flips and `recentring(opts)`, which the plan's own (`Prepared::new`,
`wgridder.rs:3369`) shares, so the PSF could in principle grid from the plan's.
Not done, because:

- it saves nothing on its own: the measurement's uvw is alive beside either
  copy at that point. A saving needs `prepare()` before the PSF and the uvw
  freed right after, so `band_columns`, and in the polarisation build
  `same_rows_and_weights` (which compares uvw before the PSF), would need the
  coordinates from elsewhere; with `-reorder` the plan's `bl` is parked in the
  file (`wgridder.rs:3455`) and would have to be read back for the pass;
- preparing first puts the plan's layout and tables beside the 2n grids, which
  may raise the PSF phase it is meant to lower;
- it needs a new gridder entry taking a borrowed `Baselines` and changes to
  three builds: a gridder change, not this issue's call.
- On this cut it would not move the peak where #505 measures: single channel's
  PSF phase is 1.412 GB under the 1.492 GB major cycle; IQUV's largest PSF
  phase 1.954 GB under its 2.191 GB clean. Only joined Stokes I's channel 1
  PSF phase (1.649 GB) sets a peak, 0.042 GB above its major cycle (1.607 GB):
  at most about -42 MB there.

## 4. Checks

- `python tools/check_all.py --quick` on glacier (db243dfd, under
  `heavy_lock.py run --slots 6 --mem 16`, through PowerShell): **PASS** in
  1,341 s (lock wait excluded, Linux leg 82 s): core tests 435 passed, root
  23 passed, pytest 2,646 passed / 174 skipped, gain-hash gate PASS,
  output-hash gate PASS (win32-amd64, reference `079b840a`), Linux leg clippy
  and 167 tests pass.
- Oracle and archive gates: not run (no result change; left to the
  coordinator's merge check).

## 5. For the coordinator

- Both dead copies #504 named were real and are freed: single-channel Stokes
  I -42 MB peak RSS (-2.8 %), IQUV `-no-reorder` -331 MB (-14.7 %), every FITS
  byte-identical (30 runs); joined Stokes I unchanged.
- Goal 2 (PSF pass `Baselines`) left: a gridder change worth at most about
  42 MB, on joined Stokes I only (section 3). Next on IQUV `-no-reorder`: the
  "group of 1: clean" phase (2.191 GB) sits 0.2 GB above its major cycle.
- No issue filed (task said not to touch GitHub).
