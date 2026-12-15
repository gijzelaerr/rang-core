# Rang: GeMClean within `data.memory_limit_gb` (issue #34, last item)

Status, 2026-11-28: **measured (section 6): Q, R and E pass; kept.** GeMClean estimates its own peak
within 1.03-1.08 x of the measured peak working set on all nine cases (never below), refuses the
unflagged pilot (10.6 GiB measured, 11.07 estimated) at 8 GiB, and the default selfcal on the held-out
pilot is byte-identical (15 FITS, both gain stores). Sections 1-5 frozen before any code (`db1d117e`;
clarification 1 `84e9ec24` and amendment A1 `928764b9` before any branch code ran). Host **glacier** (Windows,
16 threads, 63 GB; heavy lock, at most 8 slots / 24 GB for this task). Branch `gemclean-memlimit`.
Follows [selfcal-mem-34.md](selfcal-mem-34.md) (its stage B and gate Q are the design taken up
here) and [selfcal-memory.md](selfcal-memory.md).

## 1. What is left of #34

- **The solve planner is settled.** The issue's "13.6 GiB planned against 11.7 GB measured" compared
  the selfcal solve's plan with another stage's peak (selfcal-memory.md, sections 1 and 5). The solve
  is planned at `CELL_BYTES["selfcal"]` = 45 B per cell (600 s: 6.82 GiB planned, 5.99 GiB measured,
  1.138 x, the slope margin under 2 %, the safety in the fixed part). It is not retuned here: a lower
  figure risks under-predicting on a lightly flagged MS (that note's caveat).
- **What is open:** GeMClean, the child process of `image` and `selfcal`, reads no memory limit and
  has no estimate. On the grid's pilot copy (63 % of cells flagged) the default selfcal peaks at
  7.53 GiB (nash), under the default 8 GiB. The same MS without the hold-out flags would need about
  11.4 GB (estimate from the buffer report), and nothing would stop it. "The planner's prediction"
  of this task is therefore the new GeMClean estimate.

## 2. Design

1. **GeMClean option `-memory-limit <GiB>`** (rang's own; not WSClean's `-abs-mem`, which plans and
   does not refuse). Without it nothing changes. With it, on the validated path (point 3), GeMClean
   computes an estimate E of its own peak resident memory after the read, the weighting and the row
   compaction, and before the 2n PSF pass. If E is above the limit it stops with exit code 1 and a
   message that names E in GiB, the limit and what to raise; no image is written. The read itself
   (about 24 B per cell read, as on nash) comes before the check; its measured peak is part of E.
2. **E, a maximum over the phases**, from the sizes the run knows at that point: the process's own
   peak working set so far (the read and the weights, measured), its present working set, the image
   size, the gridder's grids (its own setup: nu, nv, plane group, precision), the kept rows' cells
   (dense arrays to the compaction) and the weighted cells (the clean holds 44 B per weighted cell:
   visibilities 8, weights 8, sorted index 8, stored sorted values 16, permutation 4). Phases: the 2n
   PSF pass, the plan and beam, the compaction, the major and minor cycles. Coefficients come from
   the exact buffer sizes of the memory report; a fixed part per phase is fitted on the fit cases of
   section 3 only.
3. **Validated path only:** one polarisation, `-channels-out 1`, no `-multiscale`, no
   `-gram-operator`, plan reuse on, no `-stop-rule certified`, `-floor-iterations 0`, no
   `-channel-range` or `-average-channels`, no masks. Elsewhere `-memory-limit` logs "no estimate for
   this path" and runs as without it. The selfcal images and rang's default `image` stage take the
   validated path.
4. **rang passes the limit.** `gemclean_arguments` appends `-memory-limit <data.memory_limit_gb /
   data.processes>` for `image` and `selfcal` (the only change in `core_pipeline.py`). The limit is
   per process, as `%M` and the stages' budgets are: the rang-core parent is not counted in
   GeMClean's figure. The argv in the stage summaries gains the two words; no image changes.

## 3. Cases and gates (frozen)

All on glacier, the E2 pilot rebuilt here from `cal2.ms` (`selfcal_grid.py base`; the held-out copy by
`prepare D`), run root `D:/rang/outputs/20261128-gemclean-memlimit`. Images are the selfcal round-1
argv (D's config: Briggs 0.5, 3″, threshold 3 mJy, `-j 8`, accuracy 1e-6, so double precision),
GeMClean through the extension (`python -m rang.gemclean`, as the pipeline runs it). M is GeMClean's
`peak_memory_bytes` (the peak working set on Windows).

| case | MS | size | role |
| --- | --- | --- | --- |
| F1 | held-out copy | 4096² | fit |
| F2 | held-out copy | 2048² | fit |
| V1 | base (no hold-out) | 4096² | validation, the binding case |
| V2 | base (no hold-out) | 2048² | validation |
| V3 | held-out copy | 3072² | validation |

- **Q, the estimate.** For every case, M <= E <= 1.15 M (selfcal-mem-34's frozen Q); and, when F1's
  M is below 8 GiB, F1's E too, so the default selfcal on the pilot is not refused. (If F1's M on
  glacier is above 8 GiB, B1 below runs with `memory_limit_gb` set above E instead, and that is
  reported.)
- **R, refusal.** V1 with `-memory-limit 8` stops before the PSF pass, exit 1, the message naming E;
  with `-memory-limit` above E it runs and its FITS equal V1 without the option (SHA-256).
- **E, identity.** B0: `rang-core selfcal` with D's config on main (`24572b76`), held-out copy, no
  `memory_limit_gb` set (the default 8), `-memory-report`. B1: the same on the branch, its own copy,
  so GeMClean gets `-memory-limit 8`, not binding. Every FITS of the three images and every file of
  both gain stores equal (`compare_runs.py` of selfcal-mem-34); solver records equal. No tolerance.
- **P, peaks reported** (before and after): B0's and B1's largest process and tree sum (psutil,
  `scripts/peak.py`), GeMClean's `peak_memory_bytes` per image.
- Tests: refusal message and the "no estimate" path on the public fixture; the argv change; the
  estimate's lower bound against the measured peak on the fixture.

**Clarification 1, 2026-11-28 15:50 SAST (before any F or V run; only B0, main's selfcal, had
started).** rang's default `image.wgridder_accuracy` is 1e-4, so the default `image` stage and the
default selfcal images grid in single precision; D's config (1e-6) grids in double. The estimate's
per-cell terms follow the precision's type sizes, and each precision gets its own fit and validation
cases, read under the same Q: F3 held-out 4096², F4 held-out 2048² (fit), V4 base 4096², V5 held-out
3072² (validation), all with `-wgridder-accuracy 1e-4` and otherwise F1's argv. How the fit is done
(stated before it): the fixed parts are fitted on the heap phases of the F cases run through the
`gemclean` binary (its counting allocator; the extension counts nothing on Windows), and Q is then
read on the extension's `peak_memory_bytes` for every case, F included.

**Amendment A1, 2026-11-28 15:30 SAST (design, before any branch code ran).** Section 2 point 4 said
`data.memory_limit_gb / data.processes`. gemclean runs alone: the chunk tasks that `data.processes`
divides the limit among do not run beside it. rang passes `data.memory_limit_gb` whole. No gate
changes (every case here has `processes` 1).

## 4. Decision rule

- Q, R and E pass: kept; #34 can close.
- E fails: nothing is merged.
- Q fails on the lower bound (E < M) for any case: the refusal is not kept (an estimate that
  under-predicts would let a run pass a limit it breaks); the estimate is reported, #34 stays open.
- Q fails only on the upper bound or on F1's 8 GiB: E's fixed parts may be refitted on F1 and F2
  once, dated as post hoc, and the validation cases re-read; a second failure keeps #34 open.
- The estimate is validated on glacier only (Windows working set, no huge pages); on nash it is
  unmeasured. No novelty or speed claim: a resource fix.

## 5. For the coordinator (open decisions)

- The default limit refuses as a set one does (rang's solve and chunk planners do the same). A lightly
  flagged MS of the pilot's size, which today images at about 11 GB under the default 8, will be
  refused with the figure to raise `data.memory_limit_gb` to. Planning within the limit (smaller
  plane groups, `-reorder`-style spills) is not built.

## 6. Results

Measured 2026-11-28 on **glacier** (Windows 11, heavy lock shared, 8 slots, 16 GB booked, `-j 8`,
`RAYON_NUM_THREADS=8`; another task's 4-slot check ran beside some cases). Run root
`D:/rang/outputs/20261128-gemclean-memlimit` (5.2 GB after the MS copies were deleted: the B0 and B1
run directories, the image outputs, logs). Source state: B0 ran the worktree at `24572b76`, clean,
extension built from it; the F/V cases, R1 and B1 ran the worktree at `928764b9` with the branch's code
uncommitted (dirty), the same source as commit `8c05a529` up to rustfmt and the clippy fix in a test
file; the F/V extension had zero fixed parts, R1 and B1 the fitted ones.
Pilot rebuilt from `D:/rang/outputs/20261103-gemclean-heldout/real/cal2.ms` (`selfcal_grid.py base`,
34 s; `prepare D` 8-11 s per copy): 823,500 rows x 256 channels; held-out copy 76,089,333 weighted
cells, base 152,158,164. Archive: [results/gemclean-memlimit/](results/gemclean-memlimit/) (`fit.json`
with every case's phases and inputs, the reports, `peak.json` per run, logs, scripts).

**Fit** (binary, heap phases; `scripts/fit.py`). The first fit gave a PSF part per 2n pixel of 26.9 at
4096² and 83.1 at 2048²: not a per-pixel cost. The missing term was the PSF pass's stored sorted values
(2t per weighted cell), added to `memlimit.rs` before any extension case was read (post hoc to the
binary fit, dated here). With it the fixed parts agree across sizes and precisions: per 2n pixel
8.7 / 10.6 (f64, F1 / F2) and 6.6 / 10.7 (f32, F3 / F4); beam 69.9-74.2; clean 164.5-186.6 B per pixel.
The constants are the larger of each pair, rounded up (`fixed.json`). E for each extension case is
recomputed from the inputs it recorded with these constants (the extension that ran the cases had zero
fixed parts; the final build, used for R1 and B1, prints the same figures: B1 round 1 E 7.875 GiB).

**Gate Q** (M = GeMClean's `peak_memory_bytes` through the extension; E with the 1.03 margin):

| case | MS | size | precision | M (GiB) | E (GiB) | E / M | binding phase | wall |
| --- | --- | --- | --- | ---: | ---: | ---: | --- | ---: |
| F1 | held out | 4096² | f64 | 7.517 | 7.860 | 1.046 | psf 2n | 152 s |
| F2 | held out | 2048² | f64 | 6.603 | 6.800 | 1.030 | psf 2n | 68 s |
| F3 | held out | 4096² | f32 | 6.279 | 6.793 | 1.082 | cycles | 85 s |
| F4 | held out | 2048² | f32 | 5.056 | 5.192 | 1.027 | psf 2n | 39 s |
| V1 | base | 4096² | f64 | 10.641 | 11.065 | 1.040 | cycles | 194 s |
| V2 | base | 2048² | f64 | 8.383 | 8.616 | 1.028 | cycles | 101 s |
| V3 | held out | 3072² | f64 | 6.643 | 6.892 | 1.038 | psf 2n | 83 s |
| V4 | base | 4096² | f32 | 8.592 | 9.128 | 1.062 | cycles | 137 s |
| V5 | held out | 3072² | f32 | 5.778 | 6.060 | 1.049 | psf 2n | 59 s |

Every case M <= E <= 1.15 M; F1's E is 7.86 GiB, below 8. **Q passes.** On glacier the F1 peak (7.52
GiB) matches nash's M1 (7.53).

**Gate R.** R1 = V1 with `-memory-limit 8`: stopped 17 s in, after the read, before the PSF pass, no
FITS written, exit code 2 (gemclean's error code; section 2 said 1): "the estimated peak memory,
11.06 GiB (in the major and minor cycles), is above -memory-limit 8 GiB; raise the limit to at least
11.1 (rang-core: data.memory_limit_gb), ...". V1 (`-memory-limit 1000`) and V1-plain (no option): all
five FITS SHA-256 equal. **R passes.**

**Gate E.** B0 = main `24572b76` (built in this worktree before any change), B1 = the branch, each on
its own held-out copy, D's config without `memory_limit_gb` (so the default 8; B1's gemclean argv carries
`-memory-limit 8`), `-memory-report`. `compare_runs.py`: 98 files identical, all 15 FITS and every file
of both gain stores included; the 8 that differ are the 3 `gemclean.log`, the 3 `image-report.json`
(argv, `memory_estimate`, paths, timings, peaks), `summary.json` (argv, timings) and `state.json`
(paths, times, flag-version name, binary hash) ([compare-B0-B1.json](results/gemclean-memlimit/compare-B0-B1.json)).
**E passes.**

**Peaks, before and after** (psutil, largest process / tree sum; the pipeline's wall):

| run | wall | largest process (GeMClean) | tree sum | GeMClean per image (bytes) | rang-core |
| --- | ---: | ---: | ---: | --- | ---: |
| B0 (main) | 889 s | 7,882,528 KiB (7.52 GiB) | 7,982,692 KiB | 8,070,451,200 / 8,071,708,672 / 8,071,139,328 | 6,830,080 KiB |
| B1 (branch) | 963 s | 7,882,896 KiB (7.52 GiB) | 7,983,408 KiB | 8,071,716,864 / 8,072,085,504 / 8,070,926,336 | 6,830,364 KiB |

The check changes no peak (it runs on arrays already held; the footprint scans add about 1-2 s per
image). The wall difference is a shared host's, not a speed figure.

**Outcome.** Q, R and E pass: the refusal is kept. GeMClean now respects `data.memory_limit_gb` when
`rang-core run`/`image`/`selfcal` call it, on the single-image path of one polarisation; a lightly
flagged pilot-size MS at the default 8 GiB is refused with the figure (11.1) instead of running at
10.6 GiB. Not covered (logged, not checked): several polarisations, `-channels-out` above 1, channel
selection or averaging, multiscale, the Gram operator, `-no-plan-reuse`, the certified rule, the floor
and masks (selfcal's auto-masks included: a selfcal config with `cleanmask_*` or `auto_mask` runs
unchecked). The read itself (24 B per cell read) precedes the check. Validated on glacier only. The
solve planner is unchanged (section 1). No novelty or speed claim.

**Post hoc P1, 2026-11-28 17:10 SAST (after the gates were read): threads.** Every case above ran at
`-j 8`; rang's default `image.threads` is null, so gemclean takes every core (16 on glacier). On the
held-out copy at 2048², on the final build: f32 M 5.009 / 5.025 / 5.049 GiB at `-j` 2 / 4 / 8 (E 5.192 /
5.208 / 5.193), f64 M 6.590 / 6.596 / 6.603 GiB at `-j` 2 / 4 / 8 (E 6.813 / 6.815 / 6.800; the `-j 8`
row is F2). The peak grows by at most 7 MiB per thread. `memlimit.rs` now adds 16 MiB per thread above
8 (twice that slope); nothing changes at 8 threads or fewer, so the table and the gates stand. Above 8
threads the estimate is unmeasured (the task's 8-slot share). The F4 rerun on the final build (T4j8)
prints E 5.193 GiB, `fit.py`'s 5.192 to rounding.

## 7. For the coordinator

- **Branch `gemclean-memlimit`**, not merged. Quick check passed on glacier; CI on the branch. The full
  check (oracles, archive) is left to the merge check; gemclean's images are unchanged by construction
  and by gates E and R.
- **#34 can close**: the solve planner was settled in `281a1a79` (`CELL_BYTES["selfcal"]` 45 unchanged;
  the brief's "13.6 against 11.7" compared two stages); GeMClean now has the estimate and the refusal.
- **Behaviour change at merge:** a single-channel Stokes I `image` or `selfcal` whose GeMClean estimate
  is above `data.memory_limit_gb` (default 8) now fails with the figure, the default included. A nash
  campaign that images a lightly flagged MS at the default limit would be refused mid-run; raise the
  limit in its config. Your decision whether the default should only warn (one line in
  `core_pipeline._memory_limit`).
- **Open:** paths without an estimate (section 6, outcome); standalone `gemclean`'s default model update
  (`-update-model-required`) is on the checked path but its predict phase is not in the estimate (rang
  always passes `-no-update-model-required`); an `image.gemclean` path to a binary older than this branch
  fails on the unknown `-memory-limit`; validated on glacier only (no huge pages), unmeasured on nash
  and above 8 threads.
- **Shared file:** `python/rang/core_pipeline.py`, only `gemclean_arguments`, its two call sites
  (`stage_image`, `_selfcal_image`) and the new `_memory_limit`; the selfcal input-copy and Sp/Sa
  read paths (branch `selfcal-io`) are not touched.
- **Left on disk:** `D:/rang/outputs/20261128-gemclean-memlimit` (5.2 GB; the held-out copy `H` and the
  base are deleted at hand-back).

## 8. The multiscale loop's working images (2026-12-02, branch `gemclean-mem`)

Engineering change, not a science claim: the merge bar is byte-identity, the tests and the gain-hash
gate. glacier (Windows, 16 threads, 63 GB). Before = `bb247d68` (before the conv-channel-parallel
merge), now = `3c39e073` (main), fix = `c31f4d8b`. Every timing here is one run on a shared desktop host
under the exclusive heavy lock, unless stated.

### 8.1 What the merge touched, and what it did not

The estimate E covers one path: one channel, Hogbom (section 2, point 3). The per-channel lanes of
[conv-channel-parallel.md](conv-channel-parallel.md) exist only in `run_multiscale_masked`, where
`-memory-limit` has no estimate and no refusal; there it only sizes the caches (`with_cache`). So the
#34 cases cannot have moved, and did not; the multiscale path did. E, its fitted constants and the
refusal are therefore **unchanged**. The new accounting is the multiscale loop's own budget (8.3).

### 8.2 Peaks: before, now and with the fix

Held-out pilot, the selfcal round-1 argv, through the extension; GiB, M = `peak_memory_bytes`.

| case | threads | before M / E | now M / E | fix M / E |
| --- | ---: | ---: | ---: | ---: |
| F1 (4096², f64) | 8 | 7.528 / 7.873 | 7.528 / 7.873 | 7.527 / 7.873 |
| F3 (4096², f32) | 8 | 6.288 / 6.821 | 6.284 / 6.805 | 6.267 / 6.822 |
| F1j16 (F1 at `-j 16`) | 16 | 7.5506 / 7.99873 | 7.5494 / 7.99969 | 7.5494 / 7.99963 |
| B (selfcal, default limit 8), largest of three images | 8 | 7.528 / 7.880 | 7.529 / 7.872 | 7.529 / 7.880 |
| S3L (S3 replay, multiscale, 4 channels, 3 cycles, `-memory-limit 12`; peak working set) | 16 | 12.81 / none | 14.19 / none | 12.01 / none |

- M <= E <= 8 in every #34 case. F1, F3, F1j16 and B's 15 FITS are byte-identical before, now and with
  the fix (extension of `9523c01c`).
- **F1 at 16 threads, glacier's default, is 0.3 MiB under the 8 GiB refusal** (1.3 MiB before). E moves
  with the resident memory at the check, so jitter could refuse a default selfcal of this MS, which peaks
  at 7.55 GiB. The cause is the thread term (16 MiB per thread above 8, so 128 MiB); the measured growth
  from 8 to 16 threads is 23 MiB (2.9 MiB per thread), and section 6's P1 had at most 7. Not changed
  here: loosening the refusal is a decision for the coordinator. 8 MiB per thread would give E 7.94 GiB,
  above M (7.55), with f64 evidence only.
- S3L was 0.8 GiB over its limit before the merge and 2.2 GiB over on main: +1.37 GiB from the merge.

### 8.3 The fix

- **Reserve first.** With `-memory-limit`, `with_cache` takes out of the headroom (limit less resident
  memory when the loop starts): the images the loop holds (`loop_bytes`: six per channel and seven
  more, f64), the major cycle's work space (a residual's grids, or the beams' FFT rows in a replay) and
  a lane per channel (`lane_bytes`: an `n × n` f64 image and the FFT rows of the 2n beam). The caches
  get what is left, never under the fixed 4 GB of before.
- **Cap.** `channels_at_once` keeps as many lanes as fit beside what the caches can hold, at least one;
  the per-channel passes run in groups of that size (`by_lanes`, `map_by_lanes`). No arithmetic changes;
  the log says how many channels run at once, or that even one lane and the caches do not fit.
- Without `-memory-limit` nothing changes. No new option or environment variable. No refusal is added.

### 8.4 Checks

- Unit tests: `channels_at_once_fit_the_budget`; `channels_at_once_give_the_same_bits_on_any_thread_count`
  now also runs one, two and all channels at once (both resync paths). 87 `gemclean::` tests pass.
- **S3 replays, the 14 fix runs byte-identical to their 7 main runs** (hash of the eight FITS): both resync paths,
  `-j` 16 and 4, 1 and 3 cycles, uncapped and one channel at a time, and `-auto-mask 5`. A fault in the
  driver made the arms labelled `w2` run four channels at once, so they are not a two-lane check; the
  runs below are (two lanes, 3 cycles, the FITS of main).
- **Peak against the limit, 3 cycles, `-j 16`, no `-multiscale-cache-gb`** (GiB; clean time in s, one run
  each):

  | path | limit | main peak / clean | fix peak / clean | fix: channels at once |
  | --- | ---: | ---: | ---: | --- |
  | default resync | 12 | 14.19 / 72.7 | 12.01 / 81.8 | 1 of 4 |
  | default resync | 14.5 | 14.78 / 77.5 | 12.38 / 79.5 | 2 of 4 |
  | default resync | 16 | 15.07 / 69.5 | 13.91 / 73.3 | 4 of 4 |
  | Fourier resync | 18 | 15.97 / 57.0 | 14.53 / 63.0 | 4 of 4 |
  | auto-mask 5 | 14.5 | 14.44 / 67.1 | 12.51 / 73.3 | 2 of 4 |

  The FITS are those of main in every row. The fix sits under its limit wherever the accounting says the
  run fits; main was over at 14.5 (default resync). At 12 GiB it does not fit (the 4 GB cache floor and
  one lane need 4.10 GiB against a budget of 2.04), the run says so, and it peaked 14 MiB over.
- **dev-smoke** (2 channels, 1,536², `-memory-limit 8`, every stage, exclusive hold, 16 threads): fix against
  main, and find-maxima on the fix against main, each with both resync paths. 657 hashes compared per arm;
  the only different ones are the image and selfcal `summary.json` (wall times, the output paths in `argv`,
  the hash of `image-report.json`, the GeMClean binary's hash). Every FITS, gain store, table and MS column is
  byte-identical. The extension hash in each summary shows three builds: main `8d419b10`, fix `c1de6c73`,
  find-maxima `ee4b28e6`. GeMClean's image peak: main 2.315 / fix 2.313 GiB (Fourier 2.389 / 2.387). The run was
  within the budget (2 of 2 channels at once, budget 6.7-6.8 GiB); whole bench 215-223 s per arm.
- **A discarded dev-smoke pass (12:41).** Its "0 differences" compared main with main: `maturin` had failed, as
  `rang._core` built `MultiscaleSettings` without the new `budget` field, and the script carried on with the
  installed old extension. The four arms are not used. The field is named now (`8f20d9f8`), a failed build stops
  the script, and each arm was then run again. The S3 replays use `gemclean.exe`, whose build succeeded.
- **The reserve is conservative.** Where a run fits, the fix sits 2.1, 2.1, 3.5 and 2.0 GiB under its limit
  (14.5, 16, 18, 14.5 auto-mask). At 14.5 it took two lanes where the peak left room for four (a lane is
  at most 0.375 GiB). It counts every convolver at a 2n grid's size and holds the caches at their full budget.
- **Cost: 3-11 % of the clean time** at a binding limit. It is the smaller convolver cache: at 14.5 the
  fix built 108 convolvers against 25, and the time is in `find_maxima`. The cache counts every convolver as
  a 2n one (0.75 GiB), more than the compact ones it holds, so it evicts early. Counting the true sizes
  would recover some of it; not done here.

### 8.5 F1 at 16 threads: proposal

F1 is a single-channel Hogbom run. It never enters the multiscale loop, so it has no lanes to drop and the fix
does not move it. Its margin is E's own: E 7.99969 GiB against the 8 GiB default, M 7.549 GiB.
The margin term for threads (16 MiB per thread above 8) is 128 MiB; the measured growth is 23 MiB.

- **Keep** (proposed): nothing changes, and E stays conservative. The cost is that jitter in the resident
  memory at the check (between the before and now arms: 0.02 MiB in F1 at 8 threads, 0.95 MiB at 16, 16 MiB
  in F3; one run each) can refuse the default selfcal of the pilot at 16 threads. At `-j 8` it has 0.13 GiB of room.
- **Alternative**: 8 MiB per thread. E falls to 7.94 GiB, 64 MiB under the limit, and stays 0.39 GiB above M.
  It rests on one f64 case at 16 threads (F1), so it wants F2 and F3 at `-j 16` first, the checks of section 4.

Not changed on this branch; the 8 GiB default is not touched.

### 8.6 Interruption

glacier rebooted twice without a clean shutdown on 2026-12-02, with boots at 05:34:51 and 05:45:52 SAST
(Kernel-Power 41, no minidump). The first ended the exclusive step-1 run in now/B, selfcal round 1 (last
output 05:27). The cause is not known; a link with these runs is neither shown nor excluded. The
before arm was complete and is kept; now/F1, F3 and F1j16 had finished; now/B was run again from
scratch and S3L run for the first time. The edits were on disk and intact.

### 8.7 For the coordinator

- **Merge `gemclean-mem` first**, then `find-maxima-parallel` if wanted (it contains `gemclean-mem`,
  find-maxima-parallel.md section 6: S3 minor + resync 0.96x, +1.15 GiB without a limit, no more than the fix with
  one). Default on; no option, no environment variable, no change to E or to any refusal.
- **Behaviour at merge:** the pipeline passes `-memory-limit <data.memory_limit_gb>`, default 8. A large
  multiscale image whose arrays already pass the limit gets one channel at a time (at D, 6,144² × 8, this is
  expected [E], not measured: the loop's images alone are 55 images of 0.28 GiB, 15.5 GiB). That gives up the
  conv-channel-parallel speed there, unless the configuration raises `data.memory_limit_gb` to a figure that fits.
  **The UHF gate's D image runs at the default 8, so check this before its release candidate is rebuilt.**
- Not done: counting the compact convolvers' true sizes in the cache; an estimate E for the multiscale
  path; D; the validation of the estimate on nash.
- Archive: [results/gemclean-mem-loop/](results/gemclean-mem-loop/) (runs, scripts, hashes).

## 9. The bound test at 256² (2026-12-10, issue #452, post hoc)

`estimate_bounds_the_peak_and_changes_no_image` was flaky. At its 256² image
the estimate is short, and a measured peak decided whether that showed. In a
debug build the 2n PSF pass peaked 5-7 % above its modelled bytes (62.5-63.7
MB against 59.4-59.7 MB). That is about 4 MB, inferred (not measured) to be allocator and thread overhead
that the per-pixel parts fitted in section 6 do not scale down to, and it is
beyond the 3 % margin. The estimate's measured "read and weights" phase hid it
whenever the read peaked higher (60.6-66.5 MB from run to run). On 9d2cbef3,
19 of 36 debug runs failed on nash. In release builds, and since the parallel
read (#440) in debug too, the read's peak set both the estimate and the peak,
so the check compared a measurement with itself.

The test now images 1024², where the PSF pass sets both (the estimate 26-32 MB
above the peak in 187 runs, debug and release, nash and glacier). It also
asserts that a modelled phase sets the estimate. The model, the margin and the
refusals are unchanged. Not done: a fixed term for small images. Adding one to
`with_margin` would move F1 at 16 threads (8.5) over the 8 GiB refusal, so that
is left to the coordinator. Tables and scripts:
[results/flaky-tests/](results/flaky-tests/).

## 10. Fixed overhead per thread count and side (2026-12-15, issue #463, post hoc)

Engineering measurement on glacier (shared heavy-lock holds), main `3e168ad7`,
the bound test's MS and argv (single precision) at 256², 512², 1024² and
`-j` 1, 2, 4, 8, 16: release 5 repeats per cell, debug 3 (256², 512²). The
tool is section 3's (`peak_memory_bytes`, `memory_estimate`) with the
binary's per-phase heap and working set for the PSF pass. Table, driver and
every run: [results/gemclean-mem-463/](results/gemclean-mem-463/).

- **E >= peak in all 105 runs.** At 256² the read's measured peak sets both
  (+1.5 MB); at 512² and 1024² E is 50-300 MB above the peak.
- **The 2n PSF pass sits 9-170 MB under its modelled bytes** in release and
  debug; section 9's debug excess (+3-4 MB at 256², measured on `9d2cbef3`)
  no longer exists. #498 (merged 2026-12-11) grids the pass's plane group two
  planes at a time; `grid_2n` still counts the whole group.
- **The fixed overhead** (working set less live heap at the PSF pass): release
  5.8 / 6.0 / 6.3 / 7.0 / 8.2-11.0 MB at 1 / 2 / 4 / 8 / 16 threads, at every
  side; debug 9.2-16.0 MB. It is already in E, through the resident memory at
  the check. The pass itself grows 6-9 MB from 1 to 16 threads, against E's
  thread term of 128 MiB at 16.
- **Verdict: the model is unchanged.** There is no shortfall for a fixed term
  to cover, and any term added in `with_margin` would move F1 at 16 threads
  (0.37 MiB under 8 GiB, 8.2) and the multiscale budget. With no code changed,
  F1's refusal and every image are as before; the FITS of the 105 runs are
  byte-identical across thread counts, repeats and builds at each side.
- **For the coordinator.** The model's PSF phase now overcounts by the plane
  group's undrawn grids (170 MB of 383 MB at 1024²). Counting the two planes
  held would lower E where the PSF pass binds and is expected (not measured) to give F1 at 16 threads
  room under 8 GiB. That is a refit against the F cases of section 3, which
  need the pilot copies on glacier; it is not done here.

## 11. The PSF phase counts the held planes (2026-12-15, issue #528, post hoc)

Code only, branch `psf-mem-528` from main `7117cca1`; not yet measured.
`wgridder::gridding_footprint_held` gives the work grids of a pass that
holds at most `held` w-planes' grids at a time, and gemclean's check passes
`PSF_GRIDS_HELD` (2) for `grid_2n`, in the single-scale estimate and per
channel in the multiscale one. Under `-reorder` the pass holds one, so two
is still an upper bound there. `grid_n` (the residual passes) is unchanged.
The estimate feeds only the refusal and the log, so no image changes; E
gets smaller only where the plane group is larger than two (w-gridding on,
grids within the group's 2 GiB cap) and the PSF phase binds.

Still to do on glacier before merge, as section 10 asks: refit the fixed
parts on section 3's F cases (the held-out pilot), re-read gate Q with
E >= M as the bound to watch, and check F1 at 16 threads against 8 GiB.
`core/tests/gemclean_memlimit.rs` and `gemclean_memory.rs` pass in the
cloud container; `footprint_counts_the_held_planes` (wgridder.rs) checks
the count.

### 11.1 Measured on glacier (2026-12-15)

Engineering measurement, glacier (Windows, 16 threads, 63 GB), shared
`heavy_lock.py` holds of 8 slots / 12 GB (16 slots for F1j16), beside
merge checks. Two arms, each with its own worktree, venv and release
extension: **after** = branch `psf-mem-528` at `d6519c0f`, **before** =
main `7117cca1` (the merge base). Section 3's argv through the extension
(`python -m rang.gemclean`, `-memory-limit 1000`, `-memory-report`), and the
four F*-bin fit cases through the branch's `gemclean.exe`. Archive, table and
scripts: [results/gemclean-mem-528/](results/gemclean-mem-528/).

- **Input.** The original `cal2.ms` was lost in the 2026-12-10 D: wipe. These
  cases use the rebuild of branch `cal2-rebuild`
  (`nash:~/rang-data/outputs/20261215-cal2-rebuild/cal2.ms`, copied with scp
  to `D:/rang/outputs/20261215-psf-mem-528`). All 65 of its files match
  `cal2-rebuild.sha256`. Against the lost original, 62 of 67 files are
  byte-equal, and DATA (`table.f0_TSM0`) differs deterministically, for a
  reason not yet found. The coordinator ruled that this does not matter for
  these memory-only cases: FLAG, WEIGHT_SPECTRUM and the row columns are
  equal, and so is every input to the estimate. The pilots built from it
  match section 6's counts exactly: 823,500 rows, 76,089,333 weighted cells
  held out, 152,158,164 in the base.
- **Images unchanged.** For all ten extension cases, the five FITS are
  byte-identical between the arms. F1j16's FITS equal F1's.
- **Where E moved.** `grid_2n` is equal in the two arms in eight of the ten
  cases: there the 2n pass's plane group is already at most two planes. It
  falls in F4 (1,469,253,632 to 734,626,816 B; E 5.206 to 4.908 GiB) and
  V5 (2,049,062,400 to 1,366,041,600 B; E 6.060 to 5.405 GiB). In every other
  case the arms differ by under 2 MiB (resident jitter).
- **Gate Q, E >= M: holds in all 10 cases on both arms** (table below).
  `fit528.py` recomputes E from each report's inputs with the shipped
  constants and matches the code's E in all 20 rows. F4 after the change is
  bound by "read and weights", the measured read peak. So its E >= M compares
  that read with itself (section 9's trap). The evidence for the PSF phase
  there is F4-bin's fit and V5, where psf 2n binds (E/M 1.053).
- **F1 at 16 threads against 8 GiB: still refused, on both arms.**
  - F1j16 has E 8.0072 GiB after the change and 8.0082 before, and M 7.553.
  - The branch's F1j16 with `-memory-limit 8` stopped before the PSF pass, exit 2,
    with "8.01 GiB (in the psf 2n) ... raise the limit to at least 8.1". That is
    7.35 MiB over the limit. Main's F1j16 with `-memory-limit 8` stopped the same way
    (exit 2, 8.01 GiB).
  - Main refuses it too. Section 8.2 had it 0.3 MiB under on 2026-12-02, at E
    7.99963. The 7.8 MiB since sits in the phases that carry the resident
    memory at the check (measurement 3.08 then 3.09 GiB; psf 2n 7.65 both
    times). Section 8 did not archive the inputs, so the split is not shown
    exactly.
  - #528 does not move F1: its 2n PSF pass holds one plane's grid
    (1,829,101,824 B in both arms). So section 10's expectation, room under
    8 GiB at 16 threads, is **not met**.
  - What sets F1j16's E is the thread term: 128 MiB at 16 threads, against a
    measured growth of 23 MiB (M 7.530 to 7.553 GiB). Loosening it is still the
    coordinator's decision (section 8.5).
- **Upper bound (frozen Q, E <= 1.15 M) fails in F3 (1.282) and V4 (1.204),
  on both arms**. So the cause is not #528. M has fallen since 2026-11-28
  (F3 6.279 to 5.313 GiB, V4 8.592 to 7.596) while the f32 `k_clean` stayed.
- **Refit (section 6's rule, the larger of each pair, rounded up),
  reported, not applied.**

  | | k_psf | k_beam | k_clean |
  | --- | ---: | ---: | ---: |
  | F1-bin / F2-bin (f64) | 8.73 / 10.50 | 69.95 / 74.20 | 177.80 / 9.05 |
  | F3-bin / F4-bin (f32) | 6.62 / 9.33 | 53.79 / 57.88 | 103.46 / 71.16 |
  | refit f64 / f32 | 10.5 / 9.4 | 74.2 / 57.9 | 177.8 / 103.5 |
  | shipped f64 / f32 | 10.6 / 10.7 | 74.2 / 73.9 | 186.0 / 186.7 |

  Every refit part is at or under the shipped one. `k_psf` is the part #528
  bears on, and it stays under the shipped value in all four fit cases.
  Shipped E >= M in all cases, so the rule fixed before the read keeps the
  code unchanged.

  `k_clean` disagrees between the sizes: 177.8 against 9.05 B per pixel in f64,
  and 103.5 against 71.2 in f32. Section 6 rejected a fit for that pattern
  ("not a per-pixel cost"). A possible cause, not checked: an exact term
  overcounts since #498, perhaps `grid_n`, if the residual passes also hold
  fewer planes than it counts.

  With the refit, the estimate closes the upper bound (F3 1.052, V4 1.027) and
  keeps E >= M in every case. It does not rescue F1j16 (E 8.0007 GiB).

**Gate table** (M = `peak_memory_bytes`, branch arm; E = the code's estimate with the shipped
constants; refused = E above the default 8 GiB; refit = E with the refit constants above;
[gate.md](results/gemclean-mem-528/gate.md), [fit.json](results/gemclean-mem-528/fit.json)):

| case | MS | size | prec. | threads | M (GiB) | E before | E after | E/M after | E >= M (both arms) | E <= 1.15 M | refused at 8 GiB before / after | E after, refit | phase after |
| --- | --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | --- | --- | --- | ---: | --- |
| F1 | held out | 4096² | f64 | 8 | 7.5298 | 7.8775 | 7.8774 | 1.046 | yes | yes | no / no | 7.8709 | psf 2n |
| F2 | held out | 2048² | f64 | 8 | 6.6180 | 6.8154 | 6.8155 | 1.030 | yes | yes | no / no | 6.8139 | psf 2n |
| F3 | held out | 4096² | f32 | 8 | 5.3134 | 6.8098 | 6.8094 | 1.282 | yes | no | no / no | 5.5904 | major and minor cycles |
| F4 | held out | 2048² | f32 | 8 | 4.7649 | 5.2064 | 4.9078 | 1.030 | yes | yes | no / no | 4.9078 | read and weights |
| V1 | base | 4096² | f64 | 8 | 10.6231 | 11.0654 | 11.0639 | 1.041 | yes | yes | yes / yes | 10.9320 | major and minor cycles |
| V2 | base | 2048² | f64 | 8 | 8.3362 | 8.6153 | 8.6157 | 1.034 | yes | yes | yes / yes | 8.5827 | major and minor cycles |
| V3 | held out | 3072² | f64 | 8 | 6.6560 | 6.9091 | 6.9091 | 1.038 | yes | yes | no / no | 6.9055 | psf 2n |
| V4 | base | 4096² | f32 | 8 | 7.5962 | 9.1443 | 9.1436 | 1.204 | yes | no | yes / yes | 7.8046 | major and minor cycles |
| V5 | held out | 3072² | f32 | 8 | 5.1339 | 6.0596 | 5.4047 | 1.053 | yes | yes | no / no | 5.3576 | psf 2n |
| F1j16 | held out | 4096² | f64 | 16 | 7.5533 | 8.0082 | 8.0072 | 1.060 | yes | yes | yes / yes | 8.0007 | psf 2n |

**For the coordinator.**

- **Q (E >= M) holds** in all ten cases, on both arms, with the shipped and the
  refit constants. Images are byte-identical between the arms. No code change
  came from the gate, so the branch head carries #528's code as it was.
- **F1 at 16 threads is not fixed by #528.** It was already refused on main and
  is still refused. Freeing it means a decision on the thread term (section 8.5).
- **Open, not this gate's bound:** the upper bound fails in F3 and V4 on both arms.
  A refit of the f32 `k_beam` and `k_clean` (and a look at `grid_n` since #498)
  would tighten it. That is a separate change for the decision rule of section 4.
- `cases.log` shows one "F1-bin exists" line: F1-bin had run by hand first to
  check its report, and the driver skipped it.

## 12. The residual passes' grids, and the thread term (2026-12-15, issue #532, post hoc)

Code on branch `memthread-532`, from main `404cae3f`. A first version of this
section (commit f6265d4f) proposed a refit of the fixed parts and an 8 MiB
thread term. Gijs approved it on a decision card at 11:27 UTC, on condition
that the glacier checks passed. At 12:02 UTC he set the rule that no workaround
goes in without a properly understood root cause. Under that rule the refit is
withdrawn: it covered a pattern whose cause was not known. The cause is now
found (12.1) and fixed in the estimate itself. The thread term stays at 16 MiB
(12.3), because what makes the per-thread growth is not itemised.

### 12.1 Cause: grid_n counts the whole plane group, the residual passes hold two

Since #500 (`dc6e1dab`, `MAJOR_GRIDS_HELD = 2`), the prepared plan's residual
grid and predict passes hold the grids of at most two w-planes at a time
(`GridMeasurement::prepare`, `Prepared::holding`). The estimate's `grid_n`
still came from `gridding_footprint(.., held 0)`: the whole plane group's
grids, which in the binary is up to `PLANE_GROUP` = 4 planes within 2 GiB.
#528 fixed the same miscount for the 2n PSF pass (section 11); the residual
passes were not touched.

Evidence:
- **The archived #528 reports.** The memory report's "gridder: grids" buffer
  (what the residual passes held) against the estimate's `grid_n`:
  F1-bin 1582 against 1582 MiB (plane group 2, so nothing to miscount);
  F2-bin 1378 against 689; F3-bin 1401 against 701; F4-bin 689 against 345.
- **The disagreement it caused.** `k_clean` was fitted on the heap peaks with
  the overcounted `grid_n`, so the overcount came off the fitted per-pixel
  part: f64 177.8 at 4096² (no overcount) against 9.05 at 2048². With the held
  grids, the four fit cases give f64 177.8 and 181.3, and f32 147.3 and 157.3 B
  per pixel. Those agree across sizes, as section 6's do.
- **The upper-bound failure.** F3 and V4 (f32, 4096²) overcount by 701 MiB.
  Their peak M fell by about 1 GiB after 2026-11-28 (#500 among the changes),
  and E did not fall with it.
- **Reproduced in the container** on the simulated MS of `gemclean_sim write`
  at 1024², f64: the estimate counted 207.36 MB, and the plan held 103.68 MB
  (two of four planes).

**The fix** (`cli.rs`, single-scale and multiscale estimates): `grid_n` is
`gridding_footprint_held(.., MAJOR_GRIDS_HELD)`. The test
`estimate_bounds_the_peak_and_changes_no_image` now also asserts that the
report's `grid_n` equals the "gridder: grids" buffer. Without the fix it fails
with 91.8 MB counted against 45.9 MB held. The images do not change: the
estimate feeds only the refusal, the log and the multiscale budget (the FITS
of the simulated case are byte-identical). **The constants are not changed.**

### 12.2 Gate Q re-read on #528's reports (no new run)

`scripts/refit532.py` recomputes E from each archived report's inputs with the
held `grid_n`. Table: [gate532.md](results/gemclean-mem-532/gate532.md).
- F cases and V1, V2, V4 take the held `grid_n` from the matching F*-bin
  report.
- V3 and V5 (3072²) have no binary case, so theirs is **inferred**: plane
  group 4, two planes held. Both are bound by the PSF phase, so their E does
  not move either way.

| case | prec. | threads | grid_n counted -> held (MiB) | M (GiB) | E/M shipped | E/M with the fix | E with the fix (GiB) | refused at 8 GiB, shipped / fix |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| F1 | f64 | 8 | 1582 -> 1582 | 7.5298 | 1.046 | 1.046 | 7.8774 | no / no |
| F2 | f64 | 8 | 1378 -> 689 | 6.6180 | 1.030 | 1.030 | 6.8155 | no / no |
| F3 | f32 | 8 | 1401 -> 701 | 5.3134 | 1.282 | 1.149 | 6.1047 | no / no |
| F4 | f32 | 8 | 689 -> 345 | 4.7649 | 1.030 | 1.030 | 4.9078 | no / no |
| V1 | f64 | 8 | 1582 -> 1582 | 10.6231 | 1.041 | 1.041 | 11.0639 | yes / yes |
| V2 | f64 | 8 | 1378 -> 689 | 8.3362 | 1.034 | 1.028 | 8.5668 | yes / yes |
| V3 | f64 | 8 | 1773 -> 887 (inferred) | 6.6560 | 1.038 | 1.038 | 6.9091 | no / no |
| V4 | f32 | 8 | 1401 -> 701 | 7.5962 | 1.204 | 1.111 | 8.4389 | yes / yes |
| V5 | f32 | 8 | 788 -> 394 (inferred) | 5.1339 | 1.053 | 1.053 | 5.4047 | no / no |
| F1j16 | f64 | 16 | 1582 -> 1582 | 7.5533 | 1.060 | 1.060 | 8.0072 | yes / yes |

- **Q holds both ways with the fix and the shipped constants:** E >= M and
  E <= 1.15 M in all ten cases. F3 is closest to the upper bound, at 1.149.
- No refit is applied. A refit on the held `grid_n` (reported in gate532.md,
  not applied) would give f64 10.5 / 74.2 / 181.4 and f32 9.4 / 57.9 / 157.3.
  It is not needed for either bound, and the shipped parts stay at or above it.
- **F1 at 16 threads is still refused at 8 GiB** (E 8.0072, M 7.553), as
  are V1, V2 and V4, whose peaks are above 8 or within 0.4 GiB of it.

### 12.3 The thread term: not changed, its cause not known

F1j16's E is set by the 16 MiB per thread above 8. Lowering the term would let
it run, but it would be a workaround: what grows with the thread count is
not itemised. A sweep in the container measured the growth (simulated MS,
1-16 threads, 1024², 2048² and 4096²; `scripts/threads532.py`,
[threads.md](results/gemclean-mem-532/threads.md)):

| side | largest heap growth per added thread | phase |
| --- | ---: | --- |
| 1024² | 0.55 MiB | psf 2n |
| 2048² | 1.4-1.6 MiB | beam |
| 4096² | 4.4 MiB | write (peak_memory: 3.4 MiB) |

- The growth per thread **rises with the image side**, roughly threefold per
  doubling. F1j16's 3.0 MiB per thread at 4096² fits this trend.
- So a flat term is the wrong shape. 8 MiB would cover these sides but not a
  larger image; extrapolating, about 13 MiB per thread at 8192² (not measured).
- A likely source, **not confirmed**: the convolver's per-worker buffers in
  `convolver_body.rs` (`for_each_init` columns of BLOCK x m complex plus FFT
  scratch, with m the FFT length, 2n). Those scale with the side.

Until the per-thread allocations are itemised and E counts them, the term
stays at 16 MiB and F1 at 16 threads stays refused at 8 GiB. That is a
follow-up, not part of this fix.

### 12.4 Before merge (glacier)

`scripts/cases532.sh` reruns the ten extension cases on `memthread-532`, using
#528's pilots and argv. It reads E against M directly, including the inferred
`grid_n` of V3 and V5. Merge if E >= M and E <= 1.15 M in all ten cases and
every FITS equals #528's. If a case fails, nothing merges and the case is
reported.

### 12.5 Measured on glacier (2026-12-15)

Engineering measurement, glacier (Windows, 16 threads, 63 GB), shared
`heavy_lock.py` holds of 8 slots / 12 GB (16 slots for F1j16), beside merge
checks and DD17. Two arms, each with its own worktree, venv and release
extension: **branch** = `memthread-532` at `f841ad16`, **main** = `b9612fc8`
(#528 merged). #528's FITS were deleted with its run root, so main is the
reference for the FITS, as #528's before arm was. Both arms ran
`scripts/cases532.sh` as written (main through `cases532-main.sh`, which
differs only in its worktree and output root). Input: the rebuilt `cal2.ms`
scp'd again from nash, all 65 files matching `cal2-rebuild.sha256`; the pilots
were rebuilt with run.sh's `base` and `prepare D` at the path the script reads,
and their records equal #528's (823,500 rows; 76,089,333 weighted held out,
152,158,164 base). A first run on `f6265d4f` (the withdrawn refit) was stopped
after F1j16 when the branch moved; its output was deleted and is not used.
Archive: [results/gemclean-mem-532/](results/gemclean-mem-532/)
(`gate-glacier.md`, `gate-glacier.json`, reports, logs).

| case | threads | grid_n MiB main -> branch | M (GiB) | E main (GiB) | E branch (GiB) | E/M branch | E >= M | E <= 1.15 M | FITS equal to main (5 each) | refused at 8 GiB | phase (branch) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- | --- | --- | --- |
| F1 | 8 | 1582 -> 1582 | 7.5279 | 7.8768 | 7.8753 | 1.046 | yes | yes | yes | no | psf 2n |
| F2 | 8 | 1378 -> 689 | 6.6184 | 6.8155 | 6.8152 | 1.030 | yes | yes | yes | no | psf 2n |
| F3 | 8 | 1401 -> 701 | 5.3143 | 6.8079 | 6.1041 | 1.149 | yes | yes | yes | no | major and minor cycles |
| F4 | 8 | 689 -> 345 | 4.7645 | 4.9075 | 4.9074 | 1.030 | yes | yes | yes | no | read and weights |
| V1 | 8 | 1582 -> 1582 | 10.6245 | 11.0655 | 11.0659 | 1.042 | yes | yes | yes | yes | major and minor cycles |
| V2 | 8 | 1378 -> 689 | 8.3283 | 8.6154 | 8.5677 | 1.029 | yes | yes | yes | yes | psf 2n |
| V3 | 8 | 1773 -> 887 | 6.6563 | 6.9091 | 6.9086 | 1.038 | yes | yes | yes | no | psf 2n |
| V4 | 8 | 1401 -> 701 | 7.5856 | 9.1436 | 8.4389 | 1.112 | yes | yes | yes | yes | major and minor cycles |
| V5 | 8 | 788 -> 394 | 5.1367 | 5.4033 | 5.4051 | 1.052 | yes | yes | yes | no | psf 2n |
| F1j16 | 16 | 1582 -> 1582 | 7.5492 | 8.0076 | 8.0071 | 1.061 | yes | yes | yes | yes | psf 2n |

- **12.4's rule passes:** in all ten cases E >= M and E <= 1.15 M on the
  branch, every run exits 0, and all 50 FITS are byte-identical to main's.
- The measured E matches 12.2's re-read to within resident jitter (largest
  difference 2.2 MiB, F1, from the 4-decimal GiB figures). V3's and V5's
  inferred `grid_n` (887 and 394 MiB) is what the code counts on glacier.
- **F3 is the tightest case, at 1.1486**, 0.0014 under the bound. On main it is
  1.281, so the upper bound fails there as in 11.1.
- **Refusals at the default 8 GiB do not change:** V1, V2, V4 and F1j16
  (E 8.0071 GiB, M 7.549) are still refused, as 12.2 expected. The thread
  term stays at 16 MiB (12.3).
- No code change came from this read; the branch head's code is `f841ad16`'s.
  Merging waits on the owner's approval of this version.
