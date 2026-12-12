# gemclean-psf-peak-503 (issue #503): under `-reorder` the 2n PSF pass holds one grid

Engineering change (AGENTS.md, Claims): byte-identity and peak memory on a
cut. Branch `gemclean-psf-peak-503` from origin/main `266a9144`. Host glacier
(nash unreachable), cut timings: one exclusive `heavy_lock.py run` hold,
2026-12-12 01:35 to 01:40 (timing window). Scripts, logs and records in
`glacier/`.

## 1. What the PSF phase holds at its peak (origin/main `266a9144`)

`-memory-report` of main, IQUV `-join-polarizations -reorder`
(`glacier/probe-main-iquv-memory-report.log`): heap at its highest 1.374 GB,
in the phase ended by "entry 4: psf and beam" (entry 4: channel 1's Stokes I,
the second and last entry that grids a PSF; entries 1-3 and 5-7 share it).
Blocks of 1 MiB or more then:

| Blocks | GB | What (code) |
| --- | ---: | --- |
| 2 x 367,313,408 B | 0.735 | **the two held w-plane grids of the 2n PSF pass**: complex f32, 6776² (`core/src/wgridder.rs:2656` `grids.push`, `held` = `PSF_GRIDS_HELD = 2`, `core/src/gemclean/measure.rs:62`, through `GridMeasurement::psf_image_with` and `PolBuild::add`, `core/src/gemclean/cli.rs:3877`) |
| 3 x 58,060,800 B | 0.174 | 7.26 M x 8 B, inferred from size: entry 4's visibilities (complex f32), the pass's stored sorted values (`GridWork::stored`); the third not pinned down (perhaps the sorted visibility index) |
| 3 x 43,545,600 B | 0.131 | 1.81 M rows x 3 x f64, inferred from size: entry 4's uvw, the gridder's `Baselines` ("uvw per row" in the buffer table), and entry 0's uvw, kept until channel 0's last polarisation is in (`drop_uvw`) |
| 3 x 33,587,208 B | 0.101 | 2049² x f64: not pinned down (the pass's per-pixel tables at side 4096 are of this size) |
| 1 x 67,108,864 B | 0.067 | the PSF output, 4096² f32 (`psf_image_held`'s `out`) |
| rest | 0.166 | weights (29 MB), smaller tables and blocks |

So the two grids are 53 % of the peak; nothing else is above 0.18 GB.

## 2. Change

`GridMeasurement::psf_image_held(side, wgridding, held)`;
`psf_image_with` is it with `PSF_GRIDS_HELD = 2`, unchanged. `PolBuild::add`
(the polarisation build) passes `REORDER_PSF_GRIDS_HELD = 1` when the run has
`-reorder` (its `vis_file`), else `PSF_GRIDS_HELD`.

- Same bits: `wgridder::vis2dirty_multi_held` grids every plane in the plane
  group's tasks whatever `held` (#498). The existing test
  `held_planes_keep_the_bits_of_the_group` checks held 1, 2, 3, 7 against
  held 0 for a PSF alone, a dirty image alone and both, groups 4 and 3, f32
  and f64, on a case where the plane group itself changes bits. No new test.
- Only under `-reorder`, which acts only in the polarisation build (it is
  ignored with one polarisation, `cli.rs` option checks), so this is the
  only `-reorder` PSF pass. Without it (Stokes I here) the PSF phase (1.692 GB)
  and the major cycle (1.694 GB) are level since #500, so one grid fewer would
  cost tap time and lower no peak. `-reorder` is the memory mode.

## 3. Measurement

Fixture, settings and `run.py` as #500 (`research/results/gemclean-major-mem-500`):
stop28's `h5.ms` (simulated, 1,814,400 rows, 8 channels, 14.5 M
visibilities), copied read-only from `D:\rang\outputs\stop28-20261116\data`
to `~/Build/tmp/20261212-gemclean-psf-503` (nothing written under D:);
`-size 2048 2048 -scale 1.5asec -weight briggs 0.5 -niter 2000 -mgain 0.9
-auto-threshold 3 -channels-out 2 -join-channels -data-column DATA -j 8`,
Stokes I `-no-reorder` and IQUV `-join-polarizations -reorder`. Arms: main
(`266a9144`) and branch, interleaved, 3 runs each, then one `-memory-report`
run each (`glacier/run.py`, only `ARMS` and the docstring changed;
`img.jsonl`, `memrep.jsonl`, `runs.log`, `binaries.sha256`). Peak RSS is the
process's `PeakWorkingSetSize` after exit.

| Mode | Arm | FITS vs main-1 | peak RSS (MB, 3 runs) | wall (s, mean of 3) | PSF and beams (s, mean) |
| --- | --- | --- | --- | ---: | ---: |
| Stokes I | main | 15 equal x3 | 1,628.6-1,629.8 | 7.26 | - |
| Stokes I | branch | 15 equal x3 | 1,628.5-1,629.8 | 7.25 | - |
| IQUV | main | 51 equal x3 | 1,309.0-1,313.0 | 29.70 | 3.06 |
| IQUV | **branch** | 51 equal x3 | **998.6-1,001.2** | 29.89 | 3.18 |

Peak heap by `-memory-report` (one run per arm, FITS equal too):

| Mode | Arm | PSF phase peak | major cycle peak | run peak set by | peak RSS (MB) |
| --- | --- | ---: | ---: | --- | ---: |
| Stokes I | main | 1.692 GB | 1.694 GB | residual: predict | 1,628.1 |
| Stokes I | branch | 1.693 GB | 1.694 GB | residual: predict | 1,627.7 |
| IQUV | main | 1.376 GB | 1.021 GB | entry 4: psf and beam | 1,311.0 |
| IQUV | branch | 1.006 GB | 1.021 GB | residual: predict | 1,008.5 |

- Every FITS file of every run equals main-1's (15 Stokes I, 51 IQUV).
- IQUV `-reorder`: peak RSS 1,311 -> 1,000 MB (means of 3; -311 MB, -23.7 %); the PSF
  phase's heap peak 1.376 -> 1.006 GB, now below the major cycle, which sets
  the run's peak (the branch's highest-heap blocks: `glacier/probe-branch-iquv-memory-report.log`).
  PSF and beams +0.12 s (+4 %), wall +0.19 s (+0.6 %).
- Stokes I: unchanged by construction (same `held`), equal RSS and wall.
- Cut timings on glacier, 2 PSF passes; not full-size.

## 4. Checks

- `python tools/check_all.py --quick` on glacier (3ad319c3, under
  `heavy_lock.py run --slots 6 --mem 16`, through PowerShell): **PASS** in
  1,358 s (lock wait excluded, Linux leg 83 s): core tests 435 passed, root
  23 passed, pytest 2,646 passed / 174 skipped, gain-hash gate PASS,
  output-hash gate PASS (win32-amd64, reference `079b840a`), Linux leg clippy
  and 167 tests pass.
- Oracle and archive gates: not run (no result change; left to the
  coordinator's merge check).

## 5. For the coordinator

- Ready to merge on byte-identity (15 + 51 FITS x 3 runs per arm and the
  memory-report runs, #498's held test, the output-hash gate in the quick check).
- The uvw and 58 MB attributions in section 1 are inferred from block sizes,
  not traced; confirm before cutting them. Follow-ups are not filed as issues
  (this task was not to touch GitHub).
- No new unit test: #498's `held_planes_keep_the_bits_of_the_group` covers
  held 1 for a PSF alone in f32 and f64.
- Next on this fixture: IQUV `-reorder` now has the PSF phase (1.006 GB) and
  the major cycle's residual predict (1.021 GB) level, as Stokes I has at
  1.69 GB. A further cut needs both: in the PSF phase entry 0's uvw kept
  during entry 4 (44 MB, could be parked with its measurement) and the
  gridder's `Baselines` copy (44 MB); in the major cycle #500's held grids.
- The two probe runs (`glacier/probe-*-iquv-memory-report.log`) ran under
  the shared lock (`--slots 8 --mem 4`), not the exclusive hold.
