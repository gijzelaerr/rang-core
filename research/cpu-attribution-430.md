# Where snelkat's CPU time goes on #430's R0s row (cpu-430)

Proposed 2026-12-23, before any run. **A speed investigation, with no science claim.** Nothing in it changes
a result, a default or a bound of [caracal-compare-430.md](caracal-compare-430.md). Code:
[results/cpu-430/](results/cpu-430/). Run root: `nash:~/rang-data/outputs/20261223-cpu-430/`.

## 1. Question

On R0s, amendment 14 and amendment 16 of caracal-compare-430.md (nash, node 1's 16 cores, exclusive) give
these results for snelkat's `snel selfcal` (R, the CI wheel of `4846ab73`) and for WSClean 3.7 + QuartiCal
0.2.7, tuned, with image 3 cleaned to its threshold (Q-conv):

- **Wall:** Q-conv/R is 1.08. R takes 1,517 s and Q-conv 1,636 s.
- **CPU:** Q-conv/R is 0.50. R uses 15,545 CPU-s, 10.2 cores on average; Q-conv uses 7,829 CPU-s, about 4.8 cores.
- **Peak memory:** R's is about a third of Q-conv's (29 GB against 89 GB).
- **Where the lead is:** all of R's wall lead is in calibration, 530 s against 721 s. In imaging R is the
  slower arm, with 952 s for three images against Q's 906 s.

The question is where R's CPU goes, by component, measured against Q-conv's CPU. The components are:

- calibration solve;
- predict and degrid;
- grid and FFT;
- deconvolution;
- I/O and read;
- idle and serial time.

A second question is how R scales with thread count. Does the extra CPU buy wall time, or is it parallel overhead?

## 2. Data

- **Input:** `20261221-fair-430/K/target-flagged.ms`, amendment 14.2's checked input. It is copied with
  `cp -a` into the run root as `K/target-flagged.ms` and read only. The copy's tree SHA-256 must equal the
  `sha256` map of amendment 14's `input-check.json`; if it does not, nothing runs.
- **Staging:** amendment 14's procedure for every run.
  - Make a real copy and flag the held-out channels (`heldout.py`), then `sync`.
  - Page-cache treatment: read the MS and the arm's program files in full under the run's mask.
  - Only then does the clock start.
  - One run MS exists at a time, and it is deleted after its run.
- **Q's numba cache:** a copy of amendment 14's `numba-cache`.
- **Quota:** checked before every copy. No copy starts that could take the quota over 9,500 G
  (8,831 G on 2026-12-23).

## 3. Arms

| Arm | What | Build |
| --- | --- | --- |
| W | `snel selfcal`, `rang-selfcal-r0s.yaml` | amendment 14's CI wheel of `4846ab73` (`20261221-fair-430/venv-W`, unchanged) |
| M | the same configuration | current main `ef26764b`, built on nash with `tools/wheel/build.py` at its default distributable baseline (`target-cpu=x86-64`, run-time dispatch), as the CI wheel is built |
| Q-conv | amendment 16's arm: `q-fair.sh`'s five steps, `-parallel-gridding 3`, wgridder, dask 2 × solver 8, `-auto-mask-nmiter 12` on image 3 | amendment 14's native WSClean SIF (`d6b77253…91a6`), QuartiCal 0.2.7 in the formats SIF |

Why there are two R arms:

- W reproduces the measured 0.50 and is the anchor.
- M is what an issue would be filed against. Main has since merged #620 (sparse prediction, bit-identical)
  and #623 (MAD flagger buffers, bit-identical), and both touch R's solve.
- Thread scaling and issues are on M only.

M's FITS files are compared by SHA-256 with W's. If they are equal, M's attribution covers the same products.

## 4. Runs, thread counts and rounds

Every run takes one exclusive `heavy_lock.py run --` hold and runs at nice 19 and ionice -c3.

- **Cores:** the first N odd cores of node 1, `numactl --physcpubind=5,7,… --membind=1`. With N = 16
  these are amendment 14's cores.
- **Threads:** for R, `image.threads: N` in a copy of the configuration, with `RAYON_NUM_THREADS`,
  `OMP_NUM_THREADS`, `OPENBLAS_NUM_THREADS` and `MKL_NUM_THREADS` all set to N. N is checked against
  gemclean's report (`threads`) and against the sampler's busy-thread counts.

| Set | Arm | N | Rounds | Point |
| --- | --- | --- | --- | --- |
| P-W | W | 16 | 1 | profile: the anchor's attribution |
| P-M | M | 16 | 1 | profile: main's attribution, with py-spy |
| P-Q | Q-conv | 16 | 1 | profile: Q-conv's attribution |
| S | M | 4, 8, 12, 16 | 3 each | timed thread scaling; rotating order 16 12 8 4 / 12 8 4 16 / 8 4 16 12 |

- **Budget:** about 10 h of exclusive host time, because R at 4 threads is expected to take about an hour.
- **Validity:** a run counts as valid when its mean neighbour load is at most 4 cores, as in amendment 14.6.
  An invalid run is kept on record and repeated.
- **What is quoted:** times come from S's three rounds (median and range). The profile sets give shares
  and splits, not times. Q-conv's times are amendment 16's three rounds.

## 5. Tools

- **perf:** not available. `perf_event_paranoid` is 4 on nash and there is no root. This is recorded as
  a null, and no function-level profile of the Rust worker threads is possible.
- **`sampler.py` (new; standard library only):** pinned to node 0's core 0 and run outside the
  measured mask. Every 0.5 s it reads the following from `/proc` for every process of the run's group:
  - pid, command line and start time;
  - `utime` and `stime`, for the process and for each of its threads;
  - voluntary and involuntary context switches;
  - resident set size;
  - the host's busy time, for the neighbour load.

  It also follows the given log files and stamps each new line with the time it was seen. Its summary has
  `measure.py`'s fields (wall, CPU, peak RSS, neighbour mean and p95), so S's numbers stand beside
  amendment 14's. S runs only this sampler.
- **Built-in timers**, in every R run:
  - `selfcal`'s per-step walls (image, model, solve with `predict_seconds` and flag seconds, apply);
  - gemclean's `seconds` (read, weights, PSF and beams, write) and its per-cycle lines.
- **Profile sets only:**
  - `SNEL_PROFILE=1`, which gives per-thread CPU of the selfcal process.
  - `SNEL_GEMCLEAN_TRACE=1`, which marks the start of every w-gridder call and stage.
  - `SNEL_WGRIDDER_TIMING=1`, which gives the scan, layout, grid, FFT, degrid and corrections parts of
    every gridder call.
  - For P-M, py-spy (public PyPI, in its own venv) started as the parent of the run, because nash's
    `ptrace_scope` is 1: `py-spy record --native --subprocesses --threads --rate 20 --format speedscope`.
    It sees Python threads and the native frames under them, not the rayon workers. It is used for the
    timeline of the main threads: serial Python time, and which call a parallel phase is in.
  - P-M's wall is compared with S's 16-thread rounds. If the difference is more than 3 %, the profile is
    read for its shares only, and the note says so.
- **Q-conv's phase marks:**
  - WSClean's stdout is made line-buffered (`stdbuf -oL`), so that its inversion, deconvolution and
    prediction lines are stamped as they appear. The smoke checks this.
  - QuartiCal's own time-stamped log gives graph build against execution.
  - WSClean's summary line gives inversion, prediction and deconvolution totals.

## 6. Attribution

Each 0.5 s sample's CPU is assigned to one component, from the process it ran in and from the phase marks:

| Component | R | Q-conv |
| --- | --- | --- |
| grid + FFT (inversion) | gemclean, inside vis2dirty gridder calls | WSClean, inversion |
| predict / degrid | gemclean's dirty2vis calls; the solve's model prediction (`predict_seconds`) | WSClean, prediction (including the MODEL_DATA write of images 1 and 2) |
| deconvolution | gemclean between gridder calls inside the major cycles (minor loops, resyncs) | WSClean, deconvolution |
| calibration solve | selfcal process, solve less prediction; solver flags | QuartiCal execution |
| apply | selfcal apply | inside QuartiCal (writes CORRECTED_DATA) |
| I/O and read | gemclean read and weights; FITS writes; reads inside the solve when the py-spy timeline shows them | QuartiCal graph build; WSClean reordering; the rest of WSClean outside its three totals |
| idle / serial | per phase, N × wall − CPU, with a histogram of busy cores (threads above 0.5 core in a sample) | the same |

- **Not like for like:** Q's images write MODEL_DATA, which R's solve predicts instead. QuartiCal writes
  CORRECTED_DATA, which R's apply does separately. Every table therefore also gives the step-level split
  (images against calibration) beside the component split.
- **Spin and overhead:** these are read from three things:
  - `stime` and voluntary context switches per thread (rayon's idle workers yield);
  - CPU during phases whose py-spy main-thread stack is serial;
  - total CPU-s against N in set S.

## 7. What each finding would lead to (frozen)

1. **Total CPU-s against N.**
   - **Flat** (within 10 % from 4 to 16 threads): R does more work than Q. The cause is per component,
     and leads to items 3 and 4.
   - **Rising:** the extra CPU at 16 threads is parallel overhead or spin. File an issue on the phase that
     holds the rise, and on the default thread count if wall gains above some N are under 5 %.
2. **Wall against N.**
   - Parallel efficiency per component, `wall(4)·4 / (wall(N)·N)`.
   - A component whose wall does not fall from 8 to 16 threads is a serial or bandwidth limit, and gets an
     issue naming it.
3. **A component counts as a "concrete cause"** when either of these holds:
   - its R CPU-s exceed Q-conv's for the matching component by at least 400 CPU-s, which is 5 % of the
     7,700 CPU-s excess;
   - it holds at least 45 s of serial or idle wall at 16 threads, which is 3 % of R's wall.
4. **Each cause becomes an issue on milestone v0.8.0**, labelled `kind: speed` and one `area:`, with the
   Owner field left to the coordinator.
   - Before filing, the open `kind: speed` issues are read. A cause already covered is added as a comment
     with the numbers, not as a new issue. Examples: #133 (gridding CPU per image against WSClean's at one
     thread), #134 (strong scaling above 16 threads) and #119 (the solve using GeMClean's model visibilities).
5. **A cause that M no longer shows** (fixed by #620 or #623) is reported as fixed, with W's and M's
   numbers, and is not filed.
6. **Nulls are recorded:**
   - no component over the bar;
   - a flat CPU curve;
   - py-spy or the stdout stamping failing.

## 8. Not done, and why

- No change of R's or Q's settings. Q-conv is amendment 16's; R is `rang-selfcal-r0s.yaml` apart from
  `threads`.
- No thread scaling of Q-conv; Q keeps about 5 cores busy at 16 threads.
- No other host or field. This is one field, one host and one socket.
- No full-size timing claim. S's times are a speed investigation's measurement on a development row, not
  a release timing.

## Amendment 1 (2026-12-23, before any R0s run; only #65's 300 s cut had run, as a harness smoke): one-thread arms

**Why:** the coordinator asked for this before the runs. Per-core efficiency is to be separated from scaling
overhead. The frozen plan had no one-thread arm, so the 4/8/12/16 curve alone could not say how much of R's
CPU excess is work per core and how much is parallel overhead.

**Added sets.** Both are profiles: one round each, with the trace variables of section 5 and no py-spy.

| Set | Arm | Threads | Cores | Settings |
| --- | --- | --- | --- | --- |
| P1-M | M | 1 | node 1's core 5, `--membind=1` | `image.threads: 1`; `RAYON_NUM_THREADS`, `OMP_NUM_THREADS`, `OPENBLAS_NUM_THREADS` and `MKL_NUM_THREADS` all 1 |
| P1-Q | Q-conv | 1 | the same | `-j 1`, `-parallel-gridding 1`, QuartiCal `dask.threads 1` × `solver.threads 1`, `NUMBA_NUM_THREADS` and the BLAS variables all 1; everything else is Q-conv's |

- **Changed settings:** `-parallel-gridding 1` and dask 1 for P1-Q are changes, because Q-conv's 3 and 2 have no
  meaning on one thread. WSClean's products do not depend on `-parallel-gridding` within 14.9's rule.
- **Timing:** they run at the end of the chain, after set S. Expected: R about 4 h (15,500 CPU-s on one core,
  less any parallel overhead) and Q-conv about 2.2 h, so the chain grows to about 16-17 h.
- **Reading:**
  - Per component, the one-thread CPU-s is that tool's work per core. Section 6's component table gains
    a column R(1)/Q(1).
  - The overhead of scaling is CPU(N) − CPU(1) per component, for R at N = 4, 8, 12, 16 and for Q-conv at 16
    (P-Q).
  - Section 7's rules apply unchanged. Rule 1 ("flat" or "rising") is read from N = 1 to 16 as well as from 4
    to 16.
  - A component whose one-thread CPU-s is above Q-conv's one-thread CPU-s by the 400 CPU-s bar of rule 3 is a
    single-core cause. Its issue says so, as distinct from a scaling cause.
- **Validity:** a one-core run stays valid at a neighbour load of up to 4 cores, as for the other runs.
  The other 15 cores of node 1 stay idle under the exclusive hold.

## 9. Result (measured, nash, 2026-12-23; every set run)

Run root `nash:~/rang-data/outputs/20261223-cpu-430/`. Receipts are in
[results/cpu-430/receipts/](results/cpu-430/receipts/):

- `attrib-*.json`, the per-component tables;
- `runs.json` and `scaling.json`;
- `spy-P-M.txt`.

All 19 runs (3 profiles, 12 scaling runs, 2 one-thread arms, 2 smokes) ended rc 0 and were valid,
with a neighbour load of 0.25-0.34 cores. The chain ran 2026-12-23 08:07-21:29 SAST. Between the round-3
holds, two shared jobs of #633 step 1 ran (its release build and its staging copy) and one shared
WSClean 3.8 smoke; none overlapped an exclusive hold.

### 9.1 Checks

- **The anchor reproduces.** P-W took 1,506.6 s wall and 15,530 CPU-s, against amendment 14's W at 1,516.8 s
  and 15,545 CPU-s.
- **The trace costs nothing measurable.** P-W, the run with the trace, is the one the anchor reproduces.
- **py-spy costs about 4 %.** P-M took 1,567.8 s, against S-N16-r1's 1,504.8 s without py-spy. P-M is read for
  its shares only.
- **Main's products equal the anchor's.** All 60 of P-M's FITS images are pixel-identical to P-W's, with
  47,611 components and model flux 4.360445 Jy in both. The SHA-256 test in `result.json` compares whole
  files, so it fails on the header (version 0.7.0, `ORIGIN`). It is not a pixel test.
- **Q-conv reproduces.** P-Q took 1,661.0 s and 7,854 CPU-s, against amendment 16's 1,636 s and 7,829 CPU-s.

### 9.2 Attribution at 16 threads (P-M for R, P-Q for Q-conv; CPU-s, wall s, mean cores)

| Component | R CPU-s | R wall | R cores | Q-conv CPU-s | Q-conv wall | Q cores | R − Q CPU-s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **Deconvolution** (R: minor loops + Fourier resyncs; Q: WSClean deconvolution) | **6,651** | 463 | 14.4 | 370 | 135 | 2.7 | **+6,281** |
| Grid + FFT (R: vis2dirty and the PSF/beam set-up; Q: inversion) | 3,084 | 251 | 12.3 | 1,774 | 324 | 5.5 | +1,310 |
| Predict / degrid (R: gemclean's major cycles + the solve's model; Q: WSClean prediction + MODEL_DATA write) | 2,942 | 251 | 11.7 | 2,429 | 368 | 6.6 | +513 |
| Calibration solve (R: solve less prediction, solver flags; Q: QuartiCal execute, which also writes CORRECTED_DATA) | 1,879 | 312 | 6.0 | 3,108 | 650 | 4.8 | −1,229 |
| Apply (R only; Q's is inside the solve) | 171 | 98 | 1.7 | – | – | – | +171 |
| I/O, read and other (R: gemclean read+weights, restore+write, other; finish; Q: reorder, graph build, restore+write, finish) | 790 | 179 | – | 173 | 182 | – | +617 |
| py-spy (P-M only) | 223 | – | – | – | – | – | – |
| **Total** | **15,765** | 1,568 | 10.1 | **7,854** | 1,661 | 4.7 | **+7,911** |

- **Deconvolution is 79 % of R's excess.** The GeMClean report splits it by wall.
  - The three images have 1,625 resyncs in all (510, 564 and 551). 1,612 of them are `tau` resyncs, triggered by
    the minor cycle's error certificate (`-tau-min 0.5`).
  - The resyncs take 439 s of wall (134, 155 and 150 s per image).
  - The minor loops take 14 s and the corrections under 1 s.
  - Q's deconvolution is 31, 50 and 53 s per image (WSClean's summary).
  - The resync runs on 14-16 busy threads, so it is efficient parallel work, but there is a great deal of it.
- **Grid + FFT.** R's gridder is faster in wall than WSClean's inversion (251 s against 324 s), and it is the
  main reason the images are not slower still. It uses 1.7 times the CPU.
  - Per image, 21 vis2dirty calls and 15 dirty2vis calls (`SNEL_WGRIDDER_TIMING`).
  - vis2dirty: grid 34 s and FFT 26 s per image.
  - dirty2vis: degrid 20 s and FFT 6 s.
- **The solve's prediction predicts each model block 1.5 times.** `model` reports `blocks 4, blocks_predicted 6`
  in both rounds, on the anchor and on main.
  - `ModelRows` keeps only the last block, and the solve's `replayed_kept` reads the first time chunk twice
    (record, then resume).
  - The solve's prediction takes 139 s and 1,626 CPU-s. About a third of that, some 46 s and 540 CPU-s, is
    blocks predicted a second time.
  - Q predicts once per major cycle inside WSClean and writes MODEL_DATA. R predicts in gemclean's major cycles
    and again for the solve.
- **R's calibration uses less CPU than QuartiCal's**, and also less wall: 312 + 98 s against 650 s for the
  QuartiCal executions. This is the measured source of R's wall lead.
  - The main thread runs serial code during the solve (py-spy, P-M; the solve's 447 s over two rounds):
    - 206 s predicting the model, in the main thread's call stack; the work runs in parallel underneath;
    - 140 s in the Sd solve, 74 % of it waiting on rayon;
    - 56 s reading the MS, serial;
    - 22 s in the solver-flag pass;
    - 20 s of NumPy conversion.
  - The apply takes 88 s on the main thread, 77 % of it in MS I/O (`readv`, `write`), at 1.7 cores.
  - At the end the main thread spends 27 s hashing outputs for the receipt (SHA-256, serial).
- **Idle cores at 16 threads.** N × wall − CPU is 9,323 core-s for R (P-M) and 18,722 for Q-conv.

### 9.3 Thread scaling of R (M; three rounds, median and range; P1-M for one thread)

| Threads | Wall s (median, range) | CPU-s (median, range) | Mean cores | Efficiency vs 1 | Efficiency vs 4 | Images (3) wall | Solve (2) wall | Apply (2) wall |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 13,237.7 (one run) | 13,222 (one run) | 1.0 | 1.00 | – | 10,024 | – | 142 |
| 4 | 3,894.9 (3,890.9-3,897.0) | 13,769 (13,758-13,774) | 3.5 | 0.85 | 1.00 | 2,791 | 968 | 104 |
| 8 | 2,259.7 (2,258.4-2,266.9) | 14,115 (14,097-14,122) | 6.2 | 0.73 | 0.86 | 1,526 | 606 | 98 |
| 12 | 1,755.7 (1,751.9-1,755.9) | 14,658 (14,650-14,659) | 8.3 | 0.63 | 0.74 | 1,132 | 496 | 95 |
| 16 | 1,504.8 (1,504.7-1,512.0) | 15,416 (15,414-15,418) | 10.2 | 0.55 | 0.65 | 946 | 432 | 96 |

- **The rounds agree** to within 0.5 % in wall and 0.15 % in CPU-s.
- **Rule 1 reads "rising"**, from 4 to 16 threads (+12 %) and from 1 to 16 (+17 %, +2,194 CPU-s).
  - The images hold +1,337 of the rise from 4 to 16 (10,417 to 11,754 CPU-s).
  - The solve holds +278 (3,177 to 3,455).
  - The apply holds +26.
- **The wall gain above 12 threads is 14 %** (1,756 to 1,505 s). The frozen bar for an issue on the default
  thread count is under 5 %, so none is filed.
- **Rule 2: the apply's wall does not fall** from 8 to 16 threads (98 to 96 s; 142 s on one thread). It is a
  serial limit and gets an issue.
- **Even on one thread, R uses 1.72 times Q-conv's CPU** (13,222 against 7,674 CPU-s). Most of R's excess is
  work per core, not scaling overhead.

### 9.4 Work per core and overhead of scaling (P1-M and P1-Q, one thread; P-M and P-Q, 16 threads)

| Component | R(1) CPU-s | Q(1) CPU-s | R(1)/Q(1) | R(1) − Q(1) | R overhead, 16 − 1 | Q overhead, 16 − 1 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| **Deconvolution** | **5,418** | 302 | **17.9** | **+5,117** | +1,233 | +69 |
| Grid + FFT, PSF and beams | 2,850 | 1,753 | 1.63 | +1,098 | +234 | +21 |
| Predict / degrid (R: gemclean + the solve's model; Q: prediction + MODEL_DATA write) | 2,818 | 2,382 | 1.18 | +436 | +125 | +47 |
| Calibration solve (R: excl. predict; Q: QuartiCal execute) | 1,500 | 3,079 | 0.49 | −1,578 | +378 | +29 |
| Apply (R only) | 131 | – | – | +131 | +40 | – |
| I/O, read and other (as 9.2) | 494 | 159 | 3.1 | +335 | +296 | +14 |
| **Total** (P-M less py-spy's 223 CPU-s at 16) | **13,222** | **7,674** | **1.72** | **+5,548** | **+2,320** | **+180** |

- **R's deconvolution does 18 times WSClean's work on one core.**
  - Per image the resyncs take 1,644, 1,866 and 1,875 s of one-core wall, against 5-7 s in the minor loops.
  - The resync counts are the same as at 16 threads (510, 564, 551; `tau` 506, 561, 545).
  - 1,233 CPU-s more at 16 threads is the resync's parallel overhead. That is 53 % of R's whole scaling overhead.
- **Grid + FFT is a single-core cause**, at 1.6 times WSClean's inversion per core:
  - vis2dirty grid is 471 s per image, FFT 331 s and screen 58 s;
  - dirty2vis degrid is 309 s and FFT 70 s;
  - it scales well, with an overhead of +234.
- **Predict is just above the bar per core** (+436). The solve's prediction (1,542 CPU-s on one core)
  includes the second prediction of the first block (section 9.2).
- **R's solve does half QuartiCal's work per core** (0.49). This is R's calibration lead, and it holds on one
  thread too.
- **Q-conv's overhead of scaling is 2 %** (7,674 to 7,854). Its 16-thread run keeps 4.7 cores busy, so it barely
  scales.

### 9.5 Causes and issues (rule 3 bars: ≥ 400 CPU-s over Q-conv, or ≥ 45 s serial wall at 16 threads)

| # | Cause | Measure | Kind | Where it goes (rule 4) |
| --- | --- | --- | --- | --- |
| 1 | Joined deconvolution's Fourier resyncs: 1,625 resyncs (1,612 `tau`), as R0s runs without `-fast-subminor` | +6,281 CPU-s at 16 threads, +5,117 on one core; 79 % of the excess | single-core, plus scaling (+1,233) | comment on #633 (and #541); #633's step 1 measures `-fast-subminor` on image 1 |
| 2 | Gridding and FFT CPU per image | +1,310 at 16, +1,098 on one core (1.63×) | single-core | comment on #133 |
| 3 | The solve's model prediction: a second prediction of the first block, and a prediction GeMClean already made | +513 at 16, +436 on one core; about 540 CPU-s and 46 s re-predicted | single-core | comments on #631 and #119 |
| 4 | Serial main-thread work: the apply (96-104 s, flat from 4 to 16 threads, 1.7 cores, 77 % MS I/O), the solve's serial MS read (56 s) and solver-flag pass (22 s), and the receipt's SHA-256 (27 s) | ≥ 45 s serial wall | serial | new issue #637 |

- **Below the bar** (recorded as nulls):
  - I/O and other is +335 CPU-s on one core. It is +617 at 16 threads, from overhead.
  - Apply CPU is 171 CPU-s.
  - No component of R's solve is a cause: it uses less CPU than QuartiCal's.
- **Rule 5:** no cause has gone away on main (ef26764b) against the anchor. P-W and P-M differ by 1.5 % in CPU
  and give identical pixels.

### 9.6 What is uncertain

- **The trace windows split deconvolution from gridding by time stamps, at a sampling period of 0.5 s.**
  Work in a window shorter than one sample goes to its neighbour. The 16-thread profile (P-M) also carries
  py-spy's 4 %.
- **The predict and solve split in R's parent comes from step walls and trace lines**, not from a
  per-function profile. The py-spy figures (9.2) are on the main thread only. Rust worker threads are not
  sampled; perf is closed on nash.
- **One host, one field, one socket.** Section 8 still holds. The one-thread arms are one round each.
- **Q-conv's one-thread arm uses `-parallel-gridding 1` and dask 1**, and the comparison of work per core
  assumes these do not change WSClean's or QuartiCal's work, only its parallelism.


### 9.7 For the coordinator

- **Filed:** #637 (`kind: speed`, `area: selfcal`, v0.8.0, Owner unset).
- **Comments with numbers:** #633, #133, #631 and #119.
- **Proposed, not implemented:** every direction named in the issues. Nothing in this note changes code.
- **Next on R's CPU:**
  - #633 step 1 (`-fast-subminor` on image 1) is the test of cause 1;
  - after it, #631 and #133.
