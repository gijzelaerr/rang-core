# gemclean-clean-peak-506 (issue #506): the joined polarisation run's images widened all at once

Engineering change (AGENTS.md, Claims): byte-identity and peak memory on a
cut. Branch `gemclean-clean-peak-506` from main `9a52261b` (#505 merged;
origin/main was still at `e714dd88` when the branch was cut, the local merge
commit was not yet pushed). Host glacier (nash unreachable), cut timings.
Scripts, logs and records in `glacier/`.

## Decision rule (written after the probe, before the timed runs)

Probe: one `-memory-report` run per arm and mode (2026-12-12 06:10:59 to
06:13:06, one exclusive `heavy_lock.py run` hold, `glacier/probe-*`): every
FITS of the branch equals main's (51 IQUV `-no-reorder`, 51 IQUV `-reorder`,
15 joined Stokes I). IQUV `-no-reorder`: heap peak 2.191 GB ("group of 1:
clean") -> 1.989 GB ("residual: predict"); peak commit (`PeakPagefileUsage`)
2,113 -> 1,920 MB; peak working set unchanged (1,920 / 1,921 MB): the
widened images did not raise the resident peak, which the major cycle's
predict sets (peak rss 2.014 GB in both arms). Controls equal.

Adopt if every FITS of every timed run equals main-1's per mode and the
IQUV `-no-reorder` peak-commit ranges of the arms do not overlap (expected
about -190 MB). Peak working set is expected to overlap for every mode: a
null for peak RSS, recorded as such. The `-reorder` and joined Stokes I
controls are expected to overlap in both measures.

(Post hoc, 06:25, units only: the probe figures above were first written
as kB / 1000 (2,164 -> 1,966 MB); they are now in MB = kB / 1024 as
everywhere else in this note and in #505's. The rule is unchanged.)

## 1. What the clean phase held (main, line numbers on main `9a52261b`)

The polarisation build without `-reorder` deconvolved each group through
`run_joined_spilling` (`cli.rs:4149`), which ends in
`JoinedCompact::expand` (`joined.rs:73-86`, called at the end of
`run_joined_spilling`, `joined.rs:418`): every entry's dirty image (read
back from the spill file as `f32`), model (sparse, its touched pixels) and
residual (`f32`) widened to dense `f64` at once, before `cli.rs:4159`
compacted them back one by one. At the heap's highest point on main the
report lists 27 blocks of 33,554,432 B (2048^2 x 8): 8 dirty + 8 model + 8
residual images of the 8 IQUV entries, plus the integrated dirty, model and
residual (`Outcome`), 0.906 GB, beside the measurements and beams still held
(1.637 GB after the phase). That is the 2.191 GB "group of 1: clean" peak.

Change (branch): `run_joined_spilling_compact` (`joined.rs:427`, the same
`joined()` call with the dirty images read back, without `expand`) gives the
images in their held form, and the build widens and compacts them one at a
time (`cli.rs:4149-4172`): `Image::compact(i.into_vec()?)` per image, so
every image ends in the same form with the same values as before. The
`-reorder` path (`run_joined_spill_kept`) already kept the held form and is
untouched. New unit test `compact_outcome_widens_to_the_spilling_run`
(`joined.rs`): the held form's values equal `run_joined_spilling`'s bit for
bit, with the dirty images spilled and read back.

## 2. Measurement

Fixture as #505: stop28's `h5.ms` (simulated, 1,814,400 rows, 8 channels,
14.5 M visibilities), copied read-only from
`D:\rang\outputs\stop28-20261116\data` to
`~/Build/tmp/20261212-gemclean-clean-506` (nothing written under D:, the copy
removed afterwards). `-size 2048 2048 -scale 1.5asec -weight briggs 0.5
-niter 2000 -mgain 0.9 -auto-threshold 3 -data-column DATA
-no-update-model-required -j 8`, `-channels-out 2 -join-channels`, modes
`iquv` (`-pol IQUV -join-polarizations -no-reorder`, the changed path),
`iquvr` (the same with `-reorder`, control) and `ij` (`-pol I -no-reorder`,
#504's joined Stokes I, control). Both binaries `cargo build --release --bin
gemclean` in the same worktree (main `9a52261b`, branch `2d2fd51e`; hashes in
`glacier/binaries.sha256`). Arms interleaved, 3 runs each, in one exclusive
`heavy_lock.py run` hold 06:13:40 to 06:19:58, then one `-memory-report` run
each in a second exclusive hold 06:19:58 to 06:22:05 (`glacier/run.py`,
`guard.py` which refuses to start outside the timing window, `img.jsonl`,
`memrep.jsonl`, `runs.log`, `memrep-*-memory-report.log`). Peak working set
is the process's `PeakWorkingSetSize`, peak commit its `PeakPagefileUsage`,
both after exit; MB = kB / 1024. Cut timings on glacier, not full-size.

| Mode | Arm | FITS vs main-1 | peak working set (MB, 3 runs) | peak commit (MB, 3 runs) | wall (s, runs) |
| --- | --- | --- | --- | --- | --- |
| IQUV `-no-reorder` | main | 51 equal x3 | 1,920.4-1,921.9 | 2,101.3-2,114.2 | 23.92, 23.97, 24.30 |
| IQUV `-no-reorder` | **branch** | 51 equal x3 | 1,920.6-1,922.0 | **1,919.6-1,921.1** | 23.97, 23.98, 24.25 |
| IQUV `-reorder` | main | 51 equal x3 | 997.5-998.9 | 994.2-996.4 | 30.02, 30.43, 30.74 |
| IQUV `-reorder` | branch | 51 equal x3 | 997.9-998.9 | 994.7-995.5 | 30.40, 30.45, 30.61 |
| joined I | main | 15 equal x3 | 1,582.4-1,584.1 | 1,582.2-1,584.4 | 7.35, 7.25, 7.42 |
| joined I | branch | 15 equal x3 | 1,582.3-1,584.0 | 1,582.7-1,584.3 | 7.27, 7.39, 7.36 |

Heap by `-memory-report` (one run per arm, FITS equal too; the probe's
figures are the same):

| Mode | Arm | run peak (phase) | "group of 1: clean" most |
| --- | --- | --- | ---: |
| IQUV `-no-reorder` | main | 2.191 GB (group of 1: clean) | 2.191 GB |
| IQUV `-no-reorder` | branch | **1.989 GB** (residual: predict) | **1.980 GB** |
| IQUV `-reorder` | main / branch | 1.021 / 1.021 GB (residual: predict) | 0.954 / 0.954 GB |
| joined I | main / branch | 1.649 / 1.649 GB (channel 1: psf and beam) | - |

- Every FITS of every run equals main-1's per mode (51, 51, 15 files; 18
  timed runs, 6 report runs, 6 probe runs).
- IQUV `-no-reorder`: the clean phase's heap 2.191 -> 1.980 GB (-0.211 GB),
  under the major cycle's 1.989 GB, which is now the run's peak; peak commit
  2,109.5 -> 1,920.3 MB (means; -189 MB, -9.0 %), ranges apart. Peak working
  set **unchanged** (1,921.1 / 1,921.2 MB): the 24 widened images were never
  all resident at once (a widened sparse model is mostly untouched zero
  pages), and the resident peak is the major cycle's predict (peak rss
  2.014 GB in every phase report, both arms). Wall 24.06 / 24.07 s.
- Controls unchanged: IQUV `-reorder` and joined Stokes I overlap in both
  measures and in wall time.

Decision rule met: adopt. The saving is in committed memory (the heap the
process asks the system for: what a memory limit or the page file has to
cover), -189 MB; peak RSS is a null on this cut.

## 3. Checks

- `python tools/check_all.py --quick` on glacier (67cefd22, code and test
  as pushed; under `heavy_lock.py run --slots 6 --mem 16`, through
  PowerShell): **PASS** in 1,359 s (lock wait excluded, Linux leg 84 s):
  core tests 436 passed (the new test included), root 23 passed, pytest
  2,646 passed / 174 skipped, gain-hash gate PASS, output-hash gate PASS
  (win32-amd64, reference `079b840a`), Linux leg clippy and 167 tests pass.
- Oracle and archive gates: not run (no result change; left to the
  coordinator's merge check).

## 4. For the coordinator

- Cause: `JoinedCompact::expand` widened 24 images (8 entries x dirty,
  model, residual) at once at the end of the IQUV `-no-reorder` joined run;
  now they are widened and compacted one at a time. Every FITS
  byte-identical (30 runs); heap peak 2.191 -> 1.989 GB, peak commit
  -189 MB (-9.0 %); peak working set unchanged (null), wall unchanged.
- The IQUV `-no-reorder` peak is now the major cycle's "residual: predict"
  (1.989 GB heap, 2.014 GB resident), the same as before for RSS: a further
  RSS cut has to come from the major cycle (eight entries' visibilities
  0.464 GB, plans' sorted index 0.116 GB, baselines 0.087 GB, beams
  0.403 GB held throughout).
- No issue filed (task said not to touch GitHub).
