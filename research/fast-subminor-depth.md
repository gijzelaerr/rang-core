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
