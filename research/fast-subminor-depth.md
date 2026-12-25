# -fast-subminor at the corrected depth on #430's R0s row (fast-subminor-depth)

Proposed 2026-12-25, frozen before any run of it. **A speed measurement, gated by image bounds.** Code:
[results/fast-subminor-depth/](results/fast-subminor-depth/) (`fsd.py`, `post-fsd.sh`,
`watchdog.sh`). Run root: `nash:~/rang-data/outputs/20261225-chain/fsd/`.

## Why

The 3.8 check ([g7-nash.md](g7-nash.md) 10.6) measured RF (R + `-fast-subminor`) as 26–29 % faster
than Q-conv and 23 % faster than R. But RF's final image stopped early: its two-cycle auto-mask budget ran
out, so it failed flux_m1 in 18 of 18 pairs. The confirmation replay on 2026-12-25
(`codex/fluxm1`, `research/results/fluxm1-633/README.md`) reran that final image with
`-auto-mask-nmiter 12`. It ended on a genuine Threshold stop, and M1 was within 0.2 % in all six Q
pairs. This note measures RF's speed at that depth, over the whole pipeline.

## Arms

- **One build for both arms:** speed-main-vs-070's `venv-M`, main `fdd42285` (each commit's own
  `tools/wheel/build.py` on nash, distributable baseline). `build.json` records the commit.
- **R:** `snel selfcal` with R0s's `rang-selfcal-r0s.yaml`, with `-auto-mask-nmiter 12` added to
  `image.extra_args`. It applies to all three images.
- **RF:** R's configuration plus `-fast-subminor`. `fsd.py prep` asserts that this equals the 3.8 check's
  rF-1 configuration plus `-auto-mask-nmiter 12`, and that R's base equals rW-1's.

## Method

- **Input.** wsc38's `K/target-flagged.ms`, copied into the run root. Its tree SHA-256 must equal
  amendment 14's `input-check.json`.
- **Staging, every run.** Amendment 14's `fair.stage`: a real copy, the held-out flags, `sync`. Then the
  MS and the venv are read in full under the mask.
- **Cores.** nash, node 1's 16 cores (5, 7, … 35), `--membind=1`, 16 threads (`r-cpu.sh`), nice 19,
  ionice -c3. One exclusive heavy_lock hold per run.
- **Measurement.** cpu-430's `sampler.py` on core 0. `SNEL_GEMCLEAN_TRACE=1` and
  `SNEL_WGRIDDER_TIMING=1` are set in both arms, as fast-subminor-r3, so that `attrib.py` can split
  the CPU.
- **Validity.** The mean neighbour load must be at most 4 cores. An invalid run is repeated, at most
  three tries.
- **Order.** Three interleaved pairs, `R-1 RF-1 R-2 RF-2 R-3 RF-3`.
- **Watchdog.** `watchdog.sh` guards against the suspected PR 650 table-write hang. After 2,400 s,
  if the run uses under 0.1 core for a minute, it writes thread states to `hang.txt` and stops the run.
- **Staged MSs.** Each staged MS is deleted after its run. The FITS of R-1 and RF-1 are kept for
  scoring.

## Scoring (frozen)

- **Five bounds.** The rF-1 reading's five R0s bounds, `caracal-compare-430/R0s/post/bounds.json`:
  q1_f 0.001, q2 0.015, flux_m1 0.002, flux_bdsf 0.002, imgdiff 0.1. `fsd.py pairs` asserts they
  equal the 3.8 check's `pairs.json` bounds.
- **Route.** The same as the 3.8 check's RF scoring:
  - `post.sh R0s … r` in `post-rf.sh`'s layout (`post-fsd.sh`): the PyBDSF catalogue, F and N with K
    and r1-Q's Q1 cell mask;
  - then `scatter.pair` (score.py final, flux.py M1, PyBDSF ratio, imgdiff) against each Q-conv run;
  - then `bounds.read_against`.
- **Gate.** The three Q-conv runs on WSClean 3.8: `q38-1`, `q38-2`, `q38-3`, from
  `20261223-wsc38/q`, with their saved scores.
  - The three 3.7 runs (`q37-1..3`) are paired and reported beside, without a gate. The rF-1 reading
    gated all six.
  - RF-1 against R-1 is reported beside.
- **Rounds.** Round 1 of each arm (R-1, RF-1) is scored. Rounds 2 and 3 must have FITS that are
  byte-identical to their arm's round 1. Any round that is not is scored too, by the same route.
- **Depth.** Every image of every run must end with a last cycle whose own stop is `Threshold`, not
  `CycleBudget` or `PeakRule`. Both forms of the mask log line are parsed: "threshold reached" and
  main's "mask construction ended".

## What is reported, and what counts

- **Medians of RF/R:**
  - wall;
  - selfcal CPU (the sampler's whole-run CPU);
  - whole-image CPU (attrib.py's `gemclean` rows);
  - deconvolution CPU (`gemclean: deconvolution (minor+resync)`);
  - peak RSS;
  - the CPU of every attrib.py stage (`stage_cpu` in `score.json`).

  CPU is the process tree's user + sys, children included (the sampler). It is the figure v0.8.0
  aims to lower, so it is quoted beside wall.

  Each is the ratio of the arms' medians, with the three per-pair ratios beside it.
- **When the result counts.** It counts only if RF passes all five bounds in all three q38 pairs, every
  round is identical to its arm's round 1 (or a differing round also passes), and every image's stop is
  genuine. R's verdict is reported beside.
- **What it replaces.** If it counts, it replaces the 26–29 % figure (RF/Q-conv) and the 23 % figure
  (RF/R) of g7-nash.md 10.6, which were measured with the early stop. If it does not count, RF has no
  speed figure at the corrected depth, and the 26–29 % figure still does not stand.
- **No other claim.** No science claim, and no change to a default.
- **Trial (done before freezing; nothing in it is read).** The runs, attribution and image summary
  went through on #65's cut (`smoke-R`, `smoke-RF`).
  - Its post stopped on that cut's gain bins ("1 gain bins, the scorer has 2"). The 300 s cut has
    fewer solution intervals than the full-MS scoring base, so a cut cannot be scored this way.
  - The scoring route was therefore tried on the 3.8 check's archived rF-1 (full size, linked as
    `arch-rF1`), using post, pairs and score.
  - Against the archived `rF-1-q38-1`, four measures reproduce exactly: flux_m1, flux_bdsf, q2 and
    imgdiff. q1_f differs by 4.4e-8 relative (1.00042198 against 1.00042203), because post's Q1
    images are not bit-reproducible: F's robust rms is 6.1979096e-5 against 6.1979098e-5.
  - That is 2,000 times smaller than the 0.1 % bound.
  - The trial's jobs ran only in gaps between job 3's exclusive runs.

## Result (2026-12-25, nash, measured)

> **Provisional (added 2026-12-25, after the result).** #674: with `-fast-subminor` a fresh, deep, unmasked image on the gemclean
> fixtures diverged to −7.41 Jy of model flux (3.44 Jy without the option), and the residual audit disagreed with the fast picks
> by up to 0.85 Jy. Until that cause is known, the `-fast-subminor` speed figures (RF/R wall 0.792 here, 0.980 on R3 in
> [fast-subminor-r3.md](fast-subminor-r3.md)) are provisional. The nash records show no start model, no FITS mask and no
> zero continued gain (#675) in any RF image of this run, of R3's RF arms or of the 3.8 check's rF runs, and total model flux
> (flux_m1, flux_bdsf) was within its bounds here; an audit disagreement inside a run whose bounds passed cannot be ruled out
> from these records.


**The speed result counts.** Every run, R and RF, was valid, exclusive and at main `fdd42285`.

- **Bounds.** RF-1 passes all five bounds in all three q38 pairs, and R-1 does too. The three q37 pairs are
  reported beside: both arms pass all of them. The rF-1 reading of g7-nash.md 10.6 gated all six pairs.
- **Rounds.** Rounds 2 and 3 of each arm are FITS-identical to its round 1.
- **Stops.** Every image's stop is a genuine Threshold. Only the "threshold reached" form of the mask line
  appeared, at mask iteration 3, in 5 major cycles.

The runs went in the order R-1, RF-1, R-2, RF-2, R-3, RF-3, from 15:00 to 17:04. Neighbour load was about
0.28 cores.

| Measure | R (1, 2, 3) | RF (1, 2, 3) | RF/R of medians | RF/R per pair |
| --- | --- | --- | ---: | --- |
| Wall (s) | 1,298.7, 1,300.6, 1,305.3 | 1,030.3, 1,028.8, 1,030.0 | **0.792** | 0.793, 0.791, 0.789 |
| Process-tree CPU (s) | 13,734.5, 13,739.7, 13,746.5 | 9,171.3, 9,166.8, 9,154.6 | **0.667** | 0.668, 0.667, 0.666 |
| Whole-image CPU, GeMClean (s) | 10,830.7, 10,838.3, 10,843.9 | 6,265.8, 6,269.2, 6,249.4 | **0.578** | 0.579, 0.578, 0.576 |
| Deconvolution CPU, minor + resync (s) | 5,866.8, 5,878.0, 5,908.9 | 1,145.9, 1,144.3, 1,155.2 | **0.195** | 0.195, 0.195, 0.196 |
| Peak RSS (GB) | 29.21, 29.22, 29.21 | 29.22, 29.21, 29.21 | 1.000 | 1.000, 1.000, 1.000 |

| Stage CPU, medians (s) | R | RF | RF/R |
| --- | ---: | ---: | ---: |
| gemclean: deconvolution (minor+resync) | 5,878.0 | 1,145.9 | 0.195 |
| gemclean: grid+FFT | 2,780.6 | 2,844.6 | 1.023 |
| gemclean: degrid/predict | 1,155.0 | 1,242.2 | 1.075 |
| gemclean: image (other) | 303.7 | 336.2 | 1.107 |
| gemclean: psf+beams (non-gridder) | 335.6 | 331.8 | 0.989 |
| gemclean: read+weights | 299.3 | 299.6 | 1.001 |
| gemclean: restore+write | 81.1 | 78.9 | 0.973 |
| selfcal: calibration (other) | 1,994.3 | 1,980.7 | 0.993 |
| selfcal: predict (solve model) | 885.6 | 901.3 | 1.018 |

**Bound values for RF-1 against q38-1, q38-2 and q38-3:**

| Measure | q38-1 | q38-2 | q38-3 | Bound |
| --- | --- | --- | --- | --- |
| flux_m1 | 0.999923 | 0.999975 | 0.999926 | 0.2 % |
| q1_f | 0.999213 | 0.999730 | 0.999409 | 0.1 % |
| q2 | 0.999852 | 1.000021 | 0.999874 | 1.5 % |
| flux_bdsf | 0.999978 | 0.999990 | 0.999986 | 0.2 % |
| imgdiff | 0.0379 | 0.0317 | 0.0346 | 0.1 |

R-1's flux_m1 is 1.000304-1.000509. RF-1 against R-1 is within all five bounds, with flux_m1 0.999469.

**Reading.**
- At the corrected depth, RF is **20.8 % faster in wall than R** and uses 33.3 % less process-tree CPU.
  The minor loop's CPU falls by a factor of 5.1.
- This replaces g7-nash.md 10.6's 23 % RF/R figure, which was measured with the early stop.
- **The RF/Q-conv figure was not measured here**, because the Q runs were not repeated. A cross-day
  ratio against the archived 3.8 Q-conv walls (q38 median 1,610.6 s, 2026-12-23) would be 0.64. Those runs
  used another day and another R commit, so it is not a figure of this protocol. The 26-29 % figure
  stands withdrawn.
- **Unmeasured at full size.** The option stays off by default, and it gets no science claim.

**Where things are.**
- Run root: `nash:~/rang-data/outputs/20261225-chain/fsd`. run.ms copies were deleted as the runs went.
  The K copy is kept until the clean-up question.
- Receipts: `results/fast-subminor-depth/receipts/`.
