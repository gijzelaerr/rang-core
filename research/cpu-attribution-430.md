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

## 9. Result

Not yet run.
