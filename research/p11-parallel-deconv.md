# P11: parallel deconvolution in subimages for GeMClean's multiscale minor loop

Branch `p11-parallel-deconv` from `origin/main` `c2784a7e`, started 2026-12-01
on glacier (Windows, 16 threads, 63 GB, RTX 4070 Ti unused). Task P11 of
[speed-research.md](speed-research.md) (section 2, row P11; section 2.2, the
WSClean parallel-deconvolution and DDFacet SSD rows), after P2
([run-speed.md](run-speed.md) 7) and P10 ([p10-fourier-minor.md](p10-fourier-minor.md)).

**Status: stage 0 measured 2026-12-01: null as frozen (section 7.1; S0 1.86
at best, rule ≥ 2.0); post hoc arms in 7.2 reach 2.5-3.2× under a design
change, not tested by a frozen rule.** Re-tested on today's defaults 2026-12-03 (section 9, amendment frozen before its runs): **null again**, S0 1.21 at best (1,024) and 0.89 (2,048). Originally: proposed, this note
committed before any code that tests it (cde4485f). Later changes are dated
amendments, labelled post hoc for results they could have seen.

**Validation class G** (AGENTS.md "Claims"): parallel deconvolution changes the
algorithm (which components are taken, near the cuts and elsewhere), so it is
not a rounding-only change and needs a frozen tolerance and an oracle. The
option is off by default; the default path must stay byte-identical.

## 1. Hypothesis, novelty, and what is not claimed

**Hypothesis.** Deconvolving GeMClean's multiscale minor cycle in subimages of
about 2,048², cut along minimum-flux paths recomputed every major cycle and
run concurrently, with the exact residual made global again once per major
cycle, makes minor + resync at least 3x faster (target 3-6x) on a 4,096²,
4-channel joined multiscale image at quality matched to the serial path, within
the tolerances of section 6.

**Novelty check.** The method is not new:

- WSClean/radler `-parallel-deconvolution <maxsize>` (docs: "values of
  1024-4096 work well"; no speed-up figure published) splits the image into a
  `ceil(n / maxsize)²` grid, finds each dividing line by a constrained Dijkstra
  minimum-|I| path inside a corridor of ±(subimage side)/4 around the nominal
  split, recomputed before every major iteration, and deconvolves each
  subimage's bounding box with its own copy of the algorithm, a mask confining
  components to the subimage, the PSF resized to the box, and a common
  major-iteration threshold `(1 − mgain) × (largest subimage peak)`. The
  subimage model is added back in full (multiscale tails may cross the
  boundary); the residual is copied back inside the boundary only. Read from
  radler's source (`cpp/algorithms/parallel_deconvolution.cc`, `cpp/math/
  dijkstra_splitter.cc`, the SKA mirror `ska-telescope/external/radler`,
  fetched 2026-12-01). Each subimage's automatic scales are derived from the
  subimage side, not the full image's.
- DDFacet SSD/SSD2 (Tasse et al. 2018) deconvolves islands independently in
  parallel with local operators.

**What is claimed** is only an engineering result: the speed of this known
method inside GeMClean, at quality matched to GeMClean's own serial path and
compared with what the same method costs WSClean in quality. **Not claimed:**
any image-quality gain, any new method, anything at D's size (6,144² × 8
channels does not fit glacier's 63 GB with both arms' working sets; the D cut
peaked at 56-61 GB on nash, which is held for the UHF release gate), and
anything with `-auto-mask` until section 5.4's piece is built.

## 2. Where the time goes (measured, from P10)

S3 at 4,096² × 4 channels, `-j 16`, exclusive on glacier (p10 5.3): minor +
resync 93.4 s default path, 61.0 s with `-multiscale-fourier-resync`, of a
127 s wall. Per sub-minor loop the cost is `kc` compact shape convolutions of
the maps, the positions scan, the components, and the resync (`kc` shape and
`kc` `2n` beam convolutions). Every FFT already uses all 16 threads, so the
subimages win only if (a) the busiest subimage needs fewer sub-minor loops
than the whole image, because each loop's peak is local, and/or (b) several
smaller FFTs at 16/k threads each run faster in total than one large FFT at
16 threads. Neither is known; stage 0 (section 4) measures their product
before any kernel code.

## 3. Design (stage 1, implemented only after a go)

GeMClean option `-parallel-deconvolution <maxsize>` (default: off), with
`MultiscaleSettings`/`Args` fields that a run without it never reads. A driver
around the existing `run_multiscale_masked`, per major cycle:

1. **Threshold, once, globally.** `t = max(-threshold, k × σ_MAD(integrated
   residual))` with `k` from `-auto-threshold`, computed on the whole image and
   passed to every subimage as an absolute threshold (no per-subimage σ).
2. **Cycle level.** `L = max(t, (1 − mgain) × P)`, with `P` the largest
   scale-biased peak over the subimages (radler's rule; each subimage's peak
   from its own find, as radler's peak-only pass). Every subimage cleans to
   `L`; a subimage whose peak is below `L` takes no components.
3. **Cuts.** For a `q × q` grid, `q = ceil(n / maxsize)`, `q − 1` vertical and
   `q − 1` horizontal cut paths on |integrated residual|, each the minimum-sum
   path across the image inside the corridor `split ± (n / q) / 4`.
   **Own implementation, not radler's code** (radler is LGPL-3.0-only; the
   GeMClean files are MIT): a monotone path (one pixel per row for a vertical
   cut, steps to the three neighbours of the next row) found by dynamic
   programming, i.e. Dijkstra restricted to monotone paths; radler also allows
   sideways steps. The cuts partition the image exactly: pixel `(x, y)` is in
   column `j` = the number of vertical cuts at or left of `x` in row `y`, and
   row `i` likewise. Ties go to the lower index. The region map of every cycle
   is written to the run's JSON (as run-length rows) for the seam metrics.
4. **Fixed square boxes.** Every subimage is deconvolved in a box of one fixed
   side `m` for all subimages and cycles: the largest region extent the
   corridors allow (`1.25 n / q` for `q = 2`, `1.5 n / q` for `q ≥ 3`, rounded
   up to an even, FFT-friendly size), placed to contain the region and clipped
   into the image. So one sub-beam per channel (from the centre `2m × 2m` of
   the dumped `2n` PSF) and one set of convolvers and twice-convolved PSFs
   serve every subimage and cycle; they are built once per run, not per
   subimage per cycle. The box's clean mask is its region (and `-fits-mask`
   where given).
5. **Concurrent subimages**, each on its own rayon pool of `max(1, j / k)`
   threads, `k` the number of subimages run at once (all of them when the
   memory budget allows); the multiscale cache budget is divided by `k`.
6. **Scales.** The full image's scale list (the automatic list of the `n × n`
   image, or `-multiscale-scales`), passed explicitly to every subimage; a
   scale whose kernel does not fit the box is an error at start, not a silent
   drop. *Departure from the serial path, recorded:* each scale's PSF peak,
   and so its gain and bias, is the circular peak on the `m × m` PSF crop, not
   on the `n × n` one; a scale can drop on the crop (#54) where it would not
   on the whole image (reported if it happens).
7. **Gather.** Each box's model is added to the global model in full (the
   multiscale tails that cross the region boundary included, as radler); the
   box residuals are discarded.
8. **Global exact resync, once per cycle.** `map_k = residual_k − B_k (model_k
   − model_major_k)` on the `2n` grid, as today's resync but once, for the
   cycle's predicted misfit change and stale diagnostics. Then the major cycle
   (gridding, or the image-domain beam in a replay) as today.
9. **Report.** Per cycle: cut-path time, crop and gather time, per-subimage
   components, sub-minor loops and seconds, and the global resync seconds,
   all inside the cycle's `minor + resync` (P0's timers); the existing keys
   keep their meaning.

**Not in stage 1:** `-auto-mask` (5.4), Gaussian shapes, a GPU path, the
Högbom (non-multiscale) path, polarisation-joined runs.

## 4. Stage 0: go/no-go, no kernel code

An upper bound on the gain, from the existing `-replay` path, before any
driver or kernel is written:

1. Dump S3 (section 5.1's settings) with `-replay-dump`: 4 channels of 4,096²
   dirty images and `2n` PSFs. Run the serial `-replay` with `-nmiter 1` (no
   auto-mask, `-auto-threshold 3`, `-mgain 0.9`, scales explicit), and read its
   cycle-1 level `L` and minor + resync `T_ser`, components and sub-minor
   loops.
2. A Python script (in `research/results/p11-parallel-deconv/`) computes the
   cuts on the dumped integrated dirty image (section 3.3's rule), and writes
   for each subimage a replay directory: the box's 4 dirty images, the centre
   `2m × 2m` of each `2n` PSF, the same cards, and the region as a FITS mask.
3. All `q²` subimage replays run at once, each `-j 16/q²`
   (`-j 4` for `q = 2`, `-j 1` for `q = 4`), `-nmiter 1`, `-threshold L`, no
   auto-threshold, the same explicit scales, under one exclusive hold. `T_par`
   = the largest subimage's minor + resync.
4. **S0 = T_ser / T_par**, for `maxsize` 2,048 (`q = 2`, `m` = 2,560) and
   1,024 (`q = 4`, `m` = 1,536). The script also reports, per subimage, its
   sub-minor loops against the serial count, and the sum of the subimages'
   components against the serial cycle's.

S0 is an upper bound: it leaves out the driver's own costs (cut paths, crops,
the global resync, the peak pass), each a few `n²` passes or `kc` FFTs per
cycle, and process start-up is outside the timer. It is measured on one cycle.
Both arms on the same dump, glacier, exclusive hold.

**Rule (frozen):** go if the better of the two `maxsize` arms gives **S0 ≥
2.0** with the subimages' total components within a factor 0.5-2 of the serial
cycle's (a sanity check that the arms did comparable work). Otherwise stop:
the outcome is a **null**, recorded here with its numbers, and no driver is
written.

## 5. Stage 2 measurement (after stage 1 is built)

### 5.1 Data

- **S3** (`D:/rang/data/20261102-gemclean-bench-sims/s3.ms`, simulated, seed
  20261103, 500 point sources log-uniform 0.1-100 mJy with their truth list in
  `s3.json`, [gemclean-benchmark.md](gemclean-benchmark.md) 2): 4,096² at 1″,
  briggs 0.5, `-channels-out 4 -join-channels -fit-spectral-pol 2
  -multiscale -mgain 0.9 -auto-threshold 3 -nmiter 3 -niter 1000000
  -multiscale-cache-gb 30`, **no `-auto-mask`** (5.4), the scale list frozen
  from the serial run's report and passed as `-multiscale-scales` to every
  arm of both tools. Primary `maxsize` 2,048; 1,024 reported.
- **dev-smoke's image stage** (the frozen cut of UHF D, real MeerKAT UHF data,
  1,536² at 6″, 2 channels out; [docs/agents/dev-fixtures.md](../docs/agents/dev-fixtures.md);
  copy on glacier in `D:/rang/tmp/20261130-run-speed/fixtures/dev-smoke`):
  quality only, with `maxsize` 768 (`q = 2`), since a 1,536² image is too small
  for a timing claim. It has extended emission, which S3 lacks.
- Not used: dev-img-3k and dev-img-replay (on nash); D and H.

### 5.2 Oracle

WSClean 3.7 (`rang-wsclean-native:3.7` on the WSL host, the version of the
GeMClean benchmark), run on S3 with the same settings (above, scales explicit)
**without and with `-parallel-deconvolution 2048`**, `-j 16`, MS on WSL's own
ext4 disk. The pair gives what the same method costs in quality in the
reference tool (its parallel-minus-serial deltas) and its speed-up as a ratio
within the pair. WSClean's absolute times on WSL are not compared with
GeMClean's on Windows.

### 5.3 Measures and frozen tolerances

All are parallel arm against serial arm of the same tool, same build, same
arguments. MFS images are the joined `-MFS-` products. σ is the serial arm's
MFS residual `σ_MAD`. The **seam band** of a GeMClean arm is the pixels
within 16 px (about 2.5 restoring-beam FWHM on S3) of any cut of any cycle,
from the run's region maps; the **corridor** is radler's search band, the
nominal split lines ± (n/q)/4, the same pixels for both tools.

| # | measure | frozen bound | gates? |
| --- | --- | --- | --- |
| G1 | MFS model total flux, \|par − ser\| / ser | ≤ max(0.5 %, 1.5 × WSClean's own) | yes |
| G2 | MFS residual σ_MAD over the image, par / ser | ≤ max(1.02, 1 + 1.5 × (WSClean's ratio − 1)) | yes |
| G3a | residual σ_MAD in the seam band, par / ser (same pixels) | ≤ 1.05 | yes |
| G3b | max \|residual\| in the seam band, par | ≤ max(1.10 × ser's in the same pixels, 3σ) | yes |
| G3c | residual σ_MAD in the corridor, par / ser | ≤ max(1.05, WSClean's own corridor ratio) | yes |
| G4 | S3 truth sources ≥ 10σ: restored MFS value at the true pixel, par / ser − 1 | median \|·\| ≤ 1 % for sources in the seam band, ≤ 0.5 % for the rest; no source off by more than 5 % in either set | yes |
| R1 | restored MFS max \|Δ\| outside the seam band, in σ | reported | no |
| R2 | components, major cycles | reported (picks differ by design; P2's ±2 % and equal cycles apply to rounding-only changes, not here) | no |
| R3 | the same G-measures for the WSClean pair, and G4 in the corridor for both tools | reported | no |
| R4 | dev-smoke image stage: G1, G2, G3a-c (no truth) | reported, with the S3 bounds marked pass or fail | no |

**Speed (S):** GeMClean's minor + resync summed over cycles (P0's timers:
cycle start to major start, including cut paths, crops, gathers, sub-beam,
convolver and twice-PSF builds and the global resync), S3 gridded, `-j 16`,
exclusive hold on glacier, **two runs per arm, the mean**. **The deciding
baseline is the default path** (no `-multiscale-fourier-resync`). Also
reported: against `-multiscale-fourier-resync` alone, and the two options
together if they compose. Peak RSS and wall reported per arm.

**Default path (B):** with the option off, every FITS of S3 and every hash of
dev-smoke's whole fixture byte-identical (SHA-256) between `origin/main` and
the branch, plus the test suite and the gain-hash gate.

### 5.4 Later piece: auto-mask

GeMClean's `AutoState` and per-scale masks live inside `run_multiscale_masked`
across cycles, with a stage change inside a cycle. A driver around it loses
that state. The auto-mask piece (global per-scale masks cropped into the boxes
and merged back inside each boundary, as radler; the stage decision taken
globally after a global resync) gets its own dated amendment before its code,
and S3 with `-auto-mask 5` (the P2/P10 settings) is then measured against the
same bounds.

### 5.5 Decision rule (frozen)

- **Gain:** S ≥ 3.0 and G1-G4 all pass on S3. The option merges, off by
  default; the default stays off until a D-size run.
- **Partial gain:** 2.0 ≤ S < 3.0 and G1-G4 pass. The option merges, off by
  default, recorded as below the 3x target.
- **Null:** S < 2.0. Recorded; the option is not merged (the note and its
  numbers are).
- **Failure:** S ≥ 2.0 and any of G1-G4 fails. Recorded with the failing
  measures; not merged as a quality-matched option.
- B must pass for any merge.

## 6. Stages and stop rules

1. This note (committed first).
2. Stage 0 (section 4). Stop with a null if its rule says so.
3. Stage 1: the driver behind the option, unit tests (the cuts partition the
   image; a one-subimage run equals the serial run's components on a small
   image; boxes and masks), B on S3 and dev-smoke.
4. Stage 2: the WSClean pair, then the GeMClean arms, scored by a script
   committed before the GeMClean parallel arm is run.
5. Hand back after stage 0 (and after stage 1 if it lands in the same
   session); each later stage is its own hand-back.

Hosts: glacier only, every CPU job through `tools/heavy_lock.py` from the main
checkout (shared with honest slots and memory for builds and quality runs,
exclusive for timings, after 21:00 or with the host otherwise idle). Wall
times in [tool-timings.md](tool-timings.md). Scratch in
`D:/rang/tmp/20261201-p11`, deleted at the end; compact results in
`research/results/p11-parallel-deconv/`.

## 7. Measurements

### 7.1 Stage 0 as frozen (2026-12-01, 21:45-22:05, glacier, exclusive hold)

Build: this branch at the note's commit plus one change outside the kernels,
`-replay`'s JSON now carries the run's `timings` (initial, minor, resync,
major, total), so that minor + resync is read rather than inferred. Dump:
S3 with section 5.1's settings, `-niter 1 -nmiter 1 -j 8`, 4 channels of
4,096² and their `2n` PSFs (beam 5.4005 px, patch 64, whole beam). Scales
frozen from the dump run and passed to every arm: 0, 21.6, 43.2, 86.4, 172.8,
345.6, 691.3, 1,382.5 px (`D:/rang/tmp/20261201-p11/scales.txt`, the
automatic list's exact doubles). Driver `D:/rang/tmp/20261201-p11/stage0.sh`,
splitter and scorer
[results/p11-parallel-deconv/stage0.py](results/p11-parallel-deconv/stage0.py),
scores [results/p11-parallel-deconv/stage0-scores.json](results/p11-parallel-deconv/stage0-scores.json).

Serial `-replay -nmiter 1 -j 16` (no auto-mask, `-auto-threshold 3`, `-mgain
0.9`): cycle-1 peak 1.0195e-1, threshold 1.6040e-3, so `L` = 1.0195e-2 (from
the 5-digit log; the crops' own components then match the serial count to
+0.1 %); 2,057 components, 13 sub-minor loops; minor + resync 14.39 s and
13.88 s (two runs).

Cuts (S3's sources lie in the central 2,048² of the 4,096² image, so the
paths run along the corridor's outer edges where the image is empty):
`maxsize` 2,048: vertical path in columns 1,551-1,908, horizontal in rows
1,995-2,323 (corridor 1,536-2,560); `maxsize` 1,024: 16 regions, every path
inside its corridor.

| arm | boxes, threads | T_par (s), run 1 / 2 | **S0** run 1 / 2 | components / serial | sub-minor loops, largest box / serial |
| --- | --- | ---: | ---: | ---: | ---: |
| `maxsize` 2,048 | 4 × 2,560², `-j 4` | 13.36 / 12.59 | **1.08 / 1.10** | 1.000 (2,058) | 12 / 13 |
| `maxsize` 1,024 | 16 × 1,536², `-j 1` | 7.75 / 7.47 | **1.86 / 1.86** | 1.001 (2,060) | 13 / 13 |

**Outcome as frozen: null.** Neither arm reaches S0 ≥ 2.0 on cycle 1 (the
better arm 1.86). By section 4's rule no driver is written.

Why: every box makes as many sub-minor loops as the whole image (12-13
against 13; a loop's depth is set by the global level, not by the box's
sources), so each box's cost is its FFT size at its thread share; one
2,560² box at 4 threads costs about what the 4,096² image costs at 16
threads. At `maxsize` 1,024 only 4 of the 16 boxes held any component; the
other 12 finished in 2.5 s and left their threads idle.

### 7.2 Post hoc arms (written after 7.1; not deciding)

Two questions the frozen test could not answer, measured the same evening on
the same dump, labelled post hoc:

| arm | serial minor + resync (s) | T_par (s) | S0 | components / serial | loops, largest box / serial |
| --- | ---: | ---: | ---: | ---: | ---: |
| cycle 1, `maxsize` 1,024, only the 4 boxes with components, `-j 4` each | 14.39 | 4.53 | **3.18** | 1.001 | 13 / 13 |
| cycle 3, `maxsize` 2,048, `-j 4` per box | 65.35 | 35.68 | 1.83 | 0.951 | 29 / 37 |
| cycle 3, `maxsize` 1,024, `-j 1` per box | 65.35 | 25.68 | 2.54 | 0.940 | 32 / 37 |

- **Threads to the boxes that have work.** The first row gives the frozen
  1,024 arm's four active boxes the 12 idle threads: 3.2×, with the same
  components (the runs are deterministic in the thread count). Part of the
  gain is skipping empty sky, which favours S3 (its sources fill a quarter of
  the image; a real MeerKAT field fills the primary beam). The other part is
  that the serial loop does not use 16 threads well (7.3): the same four boxes
  take 6.1-7.8 s at `-j 1` and 3.6-4.5 s at `-j 4`, so concurrency fills cores
  that the serial loop leaves idle.
- **A later cycle.** Cycle 3 (made by a serial `-nmiter 2` replay, whose
  residuals became a new dump; level 2.708e-4, the final threshold, 63,051
  components, 37 loops) is 65 s of S3's minor + resync against cycle 1's
  14 s, so it, not cycle 1, decides a whole run. There most boxes work (15 of
  16), loops per box fall to 29-32 of 37, and the frozen form (`-j 1` per
  box) reaches 2.54× at `maxsize` 1,024 and 1.83× at 2,048. Components fall
  5-6 % (each box stops on its own peaks; within the sanity factor).
  Caveat: without `-auto-mask`, cycle 3 cleans noise to 3σ across the whole
  image (63,051 components), the best case for spreading work over boxes;
  production runs use `-auto-mask 5`. Cycle 2 was not measured, so there is
  no whole-run figure.

### 7.3 Serial thread scaling (post hoc, 2026-12-01, glacier, exclusive)

The serial cycle-1 replay of 7.1 at `-j 1, 4, 8, 16`
([results/p11-parallel-deconv/scaling.sh](results/p11-parallel-deconv/scaling.sh)),
2,057 components in each:

| `-j` | minor + resync (s) | minor | resync | resync beam convolutions | find_maxima |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 34.47 | 11.73 | 22.74 | 17.09 | 10.00 |
| 4 | 17.11 | 6.10 | 11.01 | 6.36 | 4.36 |
| 8 | 13.06 | 4.86 | 8.20 | 3.81 | 3.12 |
| 16 | 12.41 | 4.71 | 7.70 | 3.25 | 2.91 |

16 threads give 2.8× over one, and 8 to 16 threads 5 %. The minor loop is far
from using the host. The convolutions run one channel after another (the
`for k in 0..kc` loops of `run_multiscale_masked`), each over all threads at
a size where the threads no longer pay. Running the 4 (on D: 8) channels'
convolutions concurrently (speed-research 2.2, the pfb-imaging row) would use
those cores with no change to the arithmetic, so byte-identical, and is a
smaller change than P11. (The `-j 16` figure, 12.41 s, is 10 % below 7.1's
13.88-14.39 s; the spread between sessions on this host.)

These do not change 7.1's outcome. They say that a work-aware thread
scheduler and the cost over all cycles, not cycle 1, decide whether P11 can
reach 2-3×; a stage 0 that tests that needs a dated amendment (its rule
written before it is run), which is the coordinator's call (section 8).

## 8. For the coordinator

- Stage 0 as frozen is a **null** (S0 1.08-1.10 at `maxsize` 2,048, 1.86 at
  1,024, cycle 1 of S3). No driver code was written.
- It is a null of the frozen test, not of the method: the test (cycle 1 only,
  a fixed thread share per box) covered 14 s of a run whose cycle 3 alone is
  65 s, and left 12 threads idle at `maxsize` 1,024.
- Post hoc, `maxsize` 1,024 gives 3.2× on cycle 1 with threads moved to the
  active boxes and 2.5× on cycle 3 without, but S3's geometry (sources in a
  quarter of the image) and cycle 3's noise cleaning without auto-mask
  flatter it, and cycle 2 is unmeasured.
- 7.3: the serial loop gains only 2.8× from 16 threads (5 % from 8 to 16).
  Rank first a byte-identical change, the channels' convolutions run
  concurrently, which takes part of what subimages take; then re-test P11
  on top of it.
- To reopen P11: an amendment that freezes a stage 0 over all cycles, with a
  work-aware scheduler and auto-mask, on S3 and unseen data (S1 and S2 on
  glacier, `D:/rang/data/20261102-gemclean-bench-sims/`; a real-field cut,
  dev-img-3k or a crop of dev-img-replay once nash is free), before any
  driver code.
- **2026-12-03:** the channel-parallel change is merged and the re-test on top of it is done (section 9, null again). `stage0.sh`'s paths name the deleted worktree and scratch; `retest.py` takes the root as an argument.
- Receipts: `stage0.sh`, `scaling.sh`, `scales.txt`, the four `split-*.json`
  and the scores are in [results/p11-parallel-deconv/](results/p11-parallel-deconv/);
  `stage0-scores.json` holds run 2 of the frozen arms (run 1 is in 7.1's
  table). The cycle-3 dump is the serial `-nmiter 2` replay's residual files
  with the cycle-1 dump's cards and `2n` PSFs; the `par1024a` arm is
  `par1024`'s boxes 5, 6, 9, 10 at `-j 4`. The scratch (dumps, 2.6 GB each)
  is deleted; the dump is remade in 45 s by `stage0.sh dump`.
- Licence: radler is LGPL-3.0-only; the splitter here is written from the
  algorithm (a monotone dynamic-programming path), not from radler's code.
- The only code change is `-replay`'s JSON `timings` key (dev tool output).

## 9. Amendment, 2026-12-03: stage 0 re-tested on today's defaults (glacier)

**Post hoc relative to the first freeze** (cde4485f), written and pushed before any code, build, dump or
timing of this re-test. Branch `p11-retest` from `origin/main` `c29cffd0`. Section 7.1's null stands; this
section does not change it, it asks the same question of a changed baseline and a changed candidate.

**Why.** 7.3 and section 8 named this re-test. Since 7.1 main has the channels' convolutions run at once
([conv-channel-parallel.md](conv-channel-parallel.md)) and the Fourier resync as the multiscale default
([p10-fourier-minor.md](p10-fourier-minor.md) 9). Both make the serial arm faster, and both also run inside
every box.

**Known before this was written** (so this is not a blind test): all of section 7, i.e. 1.08-1.10x
(`maxsize` 2,048) and 1.86x (1,024) as frozen, and the post hoc 3.2x (active boxes only) and 2.5x (cycle 3,
1,024); the serial cycle-1 replay with the Fourier resync on the channel-parallel build, 7.7 s at `-j 16`
(conv-channel-parallel 4.1, against 13.9-14.4 s in 7.1), and its 3-cycle run, 53.0 s.

**9.1 Data and settings.** S3 and section 4's settings, unchanged; the dump is remade with this build by
`stage0.sh dump` (the old one is deleted). One `gemclean.exe`, built `--release` from `c29cffd0`'s Rust source
(no file of `core/` changes on this branch), its SHA-256 recorded. Scales: the frozen list of `scales.txt`,
compared with the dump run's automatic list; a difference stops the re-test and is reported.
`-multiscale-cache-gb 30` for the serial run, 30 divided by the number of boxes run at once per box (as 7.1).
No `-memory-limit`, no `-auto-mask`.

**9.2 Baseline.** The serial `-replay -nmiter 1 -j 16` with **today's defaults** (no resync flag: the Fourier
resync, channels at once). Expected, not decided on: its FITS equal the archived `branch-fou-j16-n1` hashes
in `conv-channel-parallel/s3-runs.json`; a difference is reported.

**9.3 Candidate arms, the same build and the same defaults in every box.** Section 4's two, unchanged:

| arm | boxes | threads | decides |
| --- | --- | --- | --- |
| `maxsize` 2,048, cycle 1 | 4 × 2,560² | `-j 4` each | yes |
| `maxsize` 1,024, cycle 1 | 16 × 1,536² | `-j 1` each | yes |
| `maxsize` 1,024, cycle 1, only the boxes that take components | as 7.2 | `-j ⌊16 / active⌋` each | no, reported |
| `maxsize` 2,048 and 1,024, cycle 3 (7.2's construction) | as above | `-j 4`, `-j 1` | no, reported |

The last two rows are 7.2's arms. They cannot turn a missed bar into a go, and they cannot undo a met one:
they are reported so that the same questions are answered for the new defaults. `L` is read from the first
serial run of the cycle by section 4's rule and is the same for every box of every pair; the cuts are
`stage0.py split`'s, unchanged.

**9.4 Timing protocol.** Per arm, one uncounted warm-up pair and then **three pairs**, serial and candidate
back to back in one exclusive `heavy_lock.py run` hold per pair, the order alternating (serial first in pairs
1 and 3, candidate first in pair 2). One hold per pair, so that other jobs get turns between them; the GPU
lock is taken inside the hold and the memory is checked before queueing, as P10's `timing_run.sh` does. No run
starts that could overlap the booked 06:05-06:45 of 4 December.
`T` is minor + resync from the replay's `timings`; `T_par` the largest box. Also reported, not deciding: the
sum of the boxes' minor + resync, `initial` and `major`, and the wall from the first start to the last exit
(with process start-up and loading, which the driver would not have).

**9.5 Paging validity** (P10 9.5's rule; P11 had none). Per run, serial or candidate: available memory is
sampled every 0.5 s and the host's pages read in and written out are read before and after. A run is
**invalid** if available memory was ever under 2 GiB, or over 1 GiB was written out, or more than **5 GiB plus
the run's own input files** was read in (P10's bound of 5 GiB, plus the files because 16 boxes read about 6
GB of inputs themselves; written before any run). An invalid run makes its pair invalid; the pair is
repeated **once** in the same way, and the first stays in the record, labelled. If the repeat is invalid too,
the arm has that many fewer valid pairs, and with fewer than two it is undecided. Nothing else is repeated,
except a pair whose hold was disturbed by something identified, with the reason. The bounds are not changed
later.

A box that logs that the Fourier resync does not apply uses the per-loop resync, because `Auto` is the default
under test; it is reported per box and does not make the pair invalid.

**9.6 Decision rule (frozen).** Per arm **S0 = median T_ser / median T_par** over the valid pairs; the spread is
the smallest and largest per-pair ratio. The bar stays 2.0: the note gives no reason to move it.

- **Go** if the better of the two deciding arms has S0 ≥ 2.0 **and** its components (sum over the boxes) are
  within 0.5-2 of the serial count (section 4's sanity check). Then: record it and propose stage 1 here. No
  driver code, no default changed in this task.
- **Null** if neither deciding arm reaches 2.0. Then: record it and stop.
- **Undecided** if the better arm's per-pair ratios straddle 2.0. Its median is reported and the outcome is
  recorded as undecided, with no go.

A go is for stage 1's proposal only. Section 8's other conditions for reopening P11 (all cycles together,
`-auto-mask`, a work-aware scheduler, unseen data) are **not** tested here and would have to be met before
a driver; that holds whatever the outcome.

**9.7 Not covered.** D's size, `-auto-mask`, cycle 2, the driver's own costs (cut paths, crops, the peak
pass, the global resync: S0 stays an upper bound), image quality, S1/S2 and real data, other hosts.
Scratch: `D:/rang/tmp/20261203-p11-retest`, deleted at the end.

### 9.8 Result (2026-12-03, 17:02-17:20, glacier, one exclusive hold per pair, GPU lock inside)

**By the frozen rule: null.** Neither deciding arm reaches S0 ≥ 2.0. No driver code was written and no default
changed. Measured: driver [retest.py](results/p11-parallel-deconv/retest.py) (9.4's protocol; cuts and crops are
`stage0.py`'s; all four `split.json`, both sizes and both cycles, equal the archived ones), results
[retest-results.json](results/p11-parallel-deconv/retest-results.json). Build SHA-256 `6d9690e1...`, from
`c29cffd0`'s Rust source. The dump run's scale list equals `scales.txt`. `L` = 1.01950e-2 for cycle 1 and
2.70820e-4 for cycle 3, each from its first serial run.

| arm | decides | T_ser, median (s) | T_par, median (s) | **S0** | per-pair ratios | components / serial | loops, largest box / serial |
| --- | --- | ---: | ---: | ---: | --- | ---: | ---: |
| `maxsize` 2,048, cycle 1, 4 boxes, `-j 4` | yes | 7.16 | 8.07 | **0.89** | 0.95, 0.88, 0.90 | 1.000 | 12 / 13 |
| `maxsize` 1,024, cycle 1, 16 boxes, `-j 1` | yes | 7.09 | 5.86 | **1.21** | 1.22, 1.26, 1.17 | 1.001 | 13 / 13 |
| `maxsize` 1,024, cycle 1, the 4 boxes with components, `-j 4` | no | 7.14 | 2.75 | 2.60 | 2.60, 2.59, 2.58 | 1.001 | 13 / 13 |
| `maxsize` 2,048, cycle 3, 4 boxes, `-j 4` | no | 48.53 | 25.79 | 1.88 | 1.87, 1.89, 1.89 | 0.951 | 29 / 37 |
| `maxsize` 1,024, cycle 3, 16 boxes, `-j 1` | no | 48.54 | 17.62 | 2.76 | 2.74, 2.78, 2.76 | 0.940 | 32 / 37 |

S0 = median T_ser / median T_par over three counted pairs per arm, plus one uncounted warm-up pair each (ratios
0.93, 1.23, 2.57, 1.86, 2.73). No pair was invalid and none was repeated.

- **Baseline.** The serial cycle-1 replay is 7.0-7.9 s, against 13.9-14.4 s in 7.1: the defaults moved it by about
  2x. Every cycle-1 serial run's FITS equal the archived `branch-fou-j16-n1` hashes (9.2), so it is the known path. All 5
  arms' serial runs are hash-identical to each other within a cycle, and every box's FITS are identical over its
  4 pairs. Every serial run and every box used the Fourier resync (`fourier_resync` true, no fallback line), at
  1,536² and 2,560² too.
- **Why the candidate did not gain with the baseline.** The serial cycle fell by about 2x, but the largest 1,024 box at
  `-j 1` fell only from 7.5-7.8 to 5.6-6.0 s and the largest 2,048 box from 12.6-13.4 to 8.0-8.4 s. The deciding
  arms lost what they had (1.86 to 1.21, 1.10 to 0.89). This was not decomposed further.
- **Paging (9.5).** Every one of the 40 timed runs (20 serial, 20 of boxes) is valid: at most 0.08 GiB read in
  (bounds 7.5 to 10.7), 0.00 written out, available memory never under 27.7 GiB.
- **Wall, measured, not deciding** (medians, with process start and loading): 1,024 cycle 1, 14.3 s serial and
  10.9 s boxes (1.31x); 2,048 cycle 1, 14.3 and 13.1 s (1.10x).
- **Not-deciding arms.** As in 7.2 they are above 2 where only the boxes with work run and at cycle 3 with
  `maxsize` 1,024, and they cannot turn the missed bar into a go (9.3). They flatter S3: `active1024` is told which
  boxes hold components for free (the driver's peak pass is not timed), and cycle 3 cleans noise across the whole
  image without `-auto-mask`.

**Also reported (9.4), medians over the counted pairs, seconds; not deciding:**

| arm | sum of the boxes' minor + resync | serial `initial` / `major` / untimed | largest box `initial` / `major` / untimed | ratio of `total` | wall, serial / boxes |
| --- | ---: | --- | --- | ---: | --- |
| 2,048, cycle 1 | 28.98 | 0.40 / 0.43 / 1.79 | 0.43 / 0.42 / 1.14 | 0.98 | 14.35 / 13.06 |
| 1,024, cycle 1 | 20.08 | 0.38 / 0.42 / 1.74 | 0.71 / 0.22 / 1.54 | 1.17 | 14.31 / 10.92 |
| 1,024, cycle 1, active boxes | 9.44 | 0.39 / 0.43 / 1.72 | 0.16 / 0.10 / 0.44 | 2.80 | 14.28 / 4.41 |
| 2,048, cycle 3 | 90.47 | 0.44 / 0.43 / 1.40 | 0.39 / 0.26 / 1.10 | 1.84 | 55.36 / 30.44 |
| 1,024, cycle 3 | 144.83 | 0.42 / 0.42 / 1.42 | 0.61 / 0.20 / 1.49 | 2.55 | 55.40 / 22.44 |

"Untimed" is `total` minus the four timers: they do not cover the whole clean, in either arm. On `total`, which holds
everything inside the clean, the deciding arms are 0.98 and 1.17, so the outcome does not rest on where the timers stop.
After the runs `retest.py collect` was changed to fold each box's FITS hashes into one digest; its S0 values are equal
before and after.

**Stop.** The stage 1 proposal of 9.6's "go" is not made. What would be needed to ask again is section 8's list
(all cycles together, `-auto-mask`, a work-aware scheduler, unseen data), none of it measured here.

**Caveats.** S3 only, cycle 1 for the deciding arms, one host, one session of 18 minutes. The outcome is for the
frozen test, not of the method. The scratch (the dump, the crops and the runs, about 25 GB) is deleted; `retest.py`
with the commands in 9.4 remakes the crops and cycle 3 in about a minute (after the 42 s dump), the timing queue in about 20.

### 9.9 For the coordinator

- Verdict by 9.6: **null** (0.89x and 1.21x against 2.0x). P11 stays closed as section 8 left it; STATE.md is yours.
- The `active1024` and cycle 3 arms stay above 2 at `maxsize` 1,024 (2.60x, 2.76x), as 7.2's did, but were declared
  non-deciding. A test that could decide on them needs its own amendment with section 8's conditions. Your call.
- Not done: stage 1, cycle 2, all cycles together, `-auto-mask`, S1, S2 and real data, any decomposition of why the
  boxes gained less than the serial run, the full local check (no file of `core/` changed).
- The GPU lock was held once per pair (20 holds of 25-93 s) so that the other GPU user unloads its models; no GPU work ran.
