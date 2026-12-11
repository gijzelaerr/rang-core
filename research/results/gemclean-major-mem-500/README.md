# gemclean-major-mem-500 (issue #500): the major cycle holds two plane grids, not four

Engineering change (AGENTS.md, Claims): byte-identity and peak memory on a
cut. Branch `gemclean-major-mem-500` from origin/main `a51dd2d3`. Host
glacier (nash unreachable), cut timings: one exclusive `heavy_lock.py run`
hold, 2026-12-11 23:55 to 2026-12-12 00:04 (timing window). Scripts and logs
in `glacier/`.

## 1. Where the four grids are alive at once (origin/main `a51dd2d3`)

- `core/src/wgridder.rs:3238`: `Prepared` keeps one `GridWork` (`grids`)
  between passes; `release_grids` (3749) frees it only for
  `GridMeasurement::releasing_grids`, so a single-channel or joined run keeps
  the grids for the whole deconvolution.
- Predict: `Prepared::residual` (3507) calls `degrid_images` (3615), which
  grows the grids to the plane group (3160-3161: `plane_group::<T>(setup, 1)`,
  4 in the binary) and fills them four planes at a time.
- Grid: the same call then grids with `grid_images_from(..., held 0)` (3684),
  the group again (2670-2674): the same four grids, reused. So four, not
  eight, alive from "residual: predict" through "residual: grid", and kept.
- `pass_bytes` (3742) counted the four.

## 2. Change

`Prepared::holding(held)`: every prepared pass (the residual's predict and
grid, `dirty2vis`, `vis2dirty`) holds at most `held` planes' grids.
`gemclean/measure.rs` builds its plan with `MAJOR_GRIDS_HELD = 2`.

- Grid half: `grid_images_from`'s `held` from #498, the group's own tasks,
  so the same bits (#498's argument and test).
- Predict half: `degrid_images` takes `held` and degrids groups of that
  size. A plane's term of a visibility depends only on that plane's grid
  (filled by `image_to_grid` per plane) and is added to the visibility as
  `out = c + out` in ascending plane order, group after group, whatever the
  grouping; so every bit is the same for any group size (as the existing
  `plane_groups_and_kept_work_change_no_bit` already checks for groups
  1, 2, 3, 5).
- `pass_bytes` counts the held grids. It feeds only `with_cache` (the
  multiscale cache and budget under `-memory-limit`), which are documented
  and tested as value-neutral (`multiscale.rs` `cache`, `budget`).
- New test `prepared_holding_keeps_the_bits_of_the_group`: held 1, 2, 3, 7
  against held 0, groups 4 and 3, f32 and f64, on #498's crowded case:
  residual without and with a model (image and misfit), `dirty2vis`,
  `vis2dirty` bit-equal, and fewer grids held. `wgridder::tests` 13/13 pass.

## 3. Measurement

Fixture: stop28's `h5.ms` (simulated, 64 antennas, 1,814,400 rows,
8 channels, 14.5 M visibilities; `D:\rang\outputs\stop28-20261116\data`,
copied read-only to `~/Build/tmp`, nothing written to D:). dev-smoke is not
on glacier; A1 small is too small for the grids to matter. Settings as #498's
dev-smoke ones: `-size 2048 2048 -scale 1.5asec -weight briggs 0.5 -niter
2000 -mgain 0.9 -auto-threshold 3 -channels-out 2 -join-channels -data-column
DATA -j 8`, Stokes I `-no-reorder` and IQUV `-join-polarizations -reorder`;
2 major cycles, the second with a nonzero model (predict runs). Arms: main
(`a51dd2d3`), held 2 (this branch), held 1 (throwaway build), interleaved,
3 runs each (`glacier/run.py`, `glacier/img.jsonl`). Peak RSS is the
process's `PeakWorkingSetSize` after exit.

| Mode | Arm | FITS vs main-1 | peak RSS (MB, 3 runs) | wall (s, mean of 3) |
| --- | --- | --- | --- | ---: |
| Stokes I | main | 15 equal x3 | 1,806.0-1,806.6 | 7.34 |
| Stokes I | **held 2** | 15 equal x3 | **1,628.3-1,628.9** | 7.35 |
| Stokes I | held 1 | 15 equal x3 | 1,625.3-1,625.8 | 8.10 |
| IQUV | main | 51 equal x3 | 1,306.2-1,315.0 | 29.65 |
| IQUV | **held 2** | 51 equal x3 | 1,306.6-1,311.0 | 30.18 |
| IQUV | held 1 | 51 equal x3 | 1,306.5-1,312.0 | 33.72 |

Peak heap by `-memory-report`, one run per arm (`glacier/memrep.jsonl`):

| Mode | Arm | major cycle peak | PSF phase peak | run peak set by |
| --- | --- | ---: | ---: | --- |
| Stokes I | main | 1.879 GB | 1.692 GB | residual: grid |
| Stokes I | held 2 | 1.694 GB | 1.692 GB | residual: predict |
| Stokes I | held 1 | 1.602 GB | 1.692 GB | PSF and beam |
| IQUV | main | 1.205 GB | 1.375 GB | PSF and beam (entry 4) |
| IQUV | held 2 | 1.021 GB | 1.375 GB | PSF and beam |
| IQUV | held 1 | 0.930 GB | 1.375 GB | PSF and beam |

- Every FITS file of every run equals main-1's (also the memory-report runs).
- Stokes I: peak RSS -178 MB (-9.9 %), wall +0.01 s (within noise).
- IQUV `-reorder`: null on peak RSS here; the PSF phase sets the peak on
  this fixture (major cycle -184 MB heap, below it). Wall +0.5 s (+1.8 %).
- Held 1: only 3 MB more off Stokes I (the PSF phase then sets the peak),
  at +0.8 s (+10 %) and IQUV +4.1 s (+14 %). Hence held 2.
- The extra tap cost grows with the visibilities per major cycle; a cut of
  14.5 M visibilities and 2 major cycles understates it for long runs.
  Cut timings on glacier, not full-size.

## 4. Checks

- `python tools/check_all.py --quick` on glacier (14a8871f, under
  `heavy_lock.py run --slots 6 --mem 16`): **PASS** in 1,322 s (lock wait
  excluded, Linux leg 73 s): core tests 435 passed, pytest 2,646 passed /
  174 skipped, gain-hash gate PASS, output-hash gate PASS (win32-amd64,
  reference `079b840a`), Linux leg clippy and 167 tests pass.
- Oracle and archive gates: not run (no result change; left to the
  coordinator's merge check).

## 5. For the coordinator

- Ready to merge on byte-identity (15 + 51 FITS x 3 runs per arm, the unit
  test, the output-hash gate in the quick check).
- Next on this fixture: Stokes I now has the major cycle and the 2n PSF
  pass level (1.69 GB); IQUV's peak is the PSF phase of entry 4.
- The probe run of main (`glacier/probe-main-i-memory-report.log`) ran
  outside the lock (7 s).
