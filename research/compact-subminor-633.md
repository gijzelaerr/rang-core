# Compact Högbom sub-minor loops in GeMClean (#633)

**Proposal, 2026-12-23. It is frozen once Gijs says yes to it.** Codex owns the proposal, and Claude (glacier)
has reviewed it. Nothing is implemented or measured yet. Wait for Gijs's approval
before writing code. Append results below the protocol and date any change
to it, marking changes made after seeing results as post hoc.

**Licence mark — from GPL source.** The suggestion came from a review that
read GPL deconvolution code. This note and any implementation use only
snelkat's own work and published papers. The references are Clark (1980,
A&A 89, 377) on correcting a batch of components and [Offringa & Smirnov
(2017, MNRAS 471, 301)](https://arxiv.org/abs/1706.06786) on sub-minor
loops. WSClean is a black-box oracle.

## 1. Hypothesis and cause

On #430's R0s imaging cut, keeping only candidate residuals and model
increments in the sub-minor loop will at least halve deconvolution CPU time
against R0s and save at least 10% against the existing candidate loop,
while meeting the WSClean tolerances below.

The [R0s configuration](results/caracal-compare-430/rang-selfcal-r0s.yaml)
uses `single` **without** `-fast-subminor`. In the #430 profile
(`e00bcb7b:research/cpu-attribution-430.md` §9.2, P-M and P-Q, nash,
16 threads), deconvolution took 6,651 CPU-s in R and 370 in Q-conv.
The difference accounts for 79% of R's CPU excess. Across three images
the resyncs took 439 s wall and the minor loops 14 s. Of 1,625 reported
resyncs, 1,612 occurred when the ordinary working map's error bound
pushed `tau` below 0.5.

[Issue #541](major-single-541.md) already removes that reason to resync.
In [SubMinor](../core/src/gemclean.rs) and the [joined loop](../core/src/gemclean/joined.rs)
the pick and its value come from the same candidate residuals and the
exterior error bound is zero. The loops still update ordinary patches
on every pick (`subtract_patch` or `subtract_step`), keep pending steps
and rebuild full maps at the periodic and threshold checks. Comparing
against #541 separately isolates the saving from removing this work.

## 2. Proposed option

`-compact-subminor` is off by default and requires `-fast-subminor`.
Keep both existing paths when it is absent. With both flags, start each
plain or joined Högbom stage from its full residual and active mask.
Keep #541's fixed candidate set, first maximum in pixel order, channel
weights, spectral fit, image-sized PSF window, gains and stopping rules.
Update only the candidate residuals and accumulate per-channel model
increments there, with no ordinary patch updates or full-map resyncs
between picks.

Apply the increments once before a mask or stage transition. Rebuild full
working maps only where the next stage or a diagnostic needs them, including
the end-of-cycle comparison with the exact residual. Keep the major-cycle
measurement of the updated model and return its final exact residual.
The candidate updates omit PSF offsets outside the window and cannot
supply that result. Picks and the frozen mask can change relative
to R0s, so this takes the [science route](eval-ladder.md).

## 3. Frozen arms and cut

| Arm | Settings beyond the common ones |
| --- | --- |
| R | GeMClean as in R0s, ordinary Högbom |
| F | R plus `-fast-subminor` (#541 control) |
| C | F plus `-compact-subminor` |
| W | WSClean 3.7, default fast sub-minor loop, wgridder |

**Fixture first.** Repeat [#541 §4](major-single-541.md) P (plain) and
J (three joined channels), in `single` and `dual` to exercise continued
stages. Use its [settings](results/major-single-541/run.sh) and H6 from
`examples/gemclean_bench_simulate.py`, 800 points, 1024² at 1.5″, 64
antennas, 2 h at 8 s, eight channels over 1.3–1.5 GHz, 20 µJy noise.
Fix sky seed 20261702 and noise seed 20261712. Use the same MS for all
arms. These are correctness checks only.

**T2 cut — R0s image 1 alone.** This image precedes both selfcal solves.
Use [#430 amendment 14.2](caracal-compare-430.md)'s
`20261221-fair-430/K/target-flagged.ms` from the [#65 cut](selfcal-caracal-65.md),
public MeerKAT UHF block 1752418159 (SCI-20241101-MH-01, [SARAO credit](uhf-s-fetch.md)),
ILTJ153010, 225 integrations, 439,425 rows and 1,024 averaged channels.
Verify the [input hashes](results/caracal-compare-430/R0s/fair/input-check.json)
before applying [the held-out flags](results/caracal-compare-430/heldout.py)
on a copy (zero-based channel modulo 8 in {3, 4, 5, 6}). All arms read
the same flags, weights and `DATA`, field 0, without updating the MS.
No random draw or seed on this development cut. Read it once under this
rule after the fixture passes.

Use [R's first image](results/caracal-compare-430/R0s/fair/r1-split/W-selfcal-summary.json)
and [W's image-1 settings](results/caracal-compare-430/R0s/fair/q-fair.sh).
Fix Stokes I, 4096² at 2″, Briggs 0, padding 1.3, no MF weighting,
gridder accuracy 1e-4, three joined channels with a two-term spectral fit,
`-gain 0.1 -mgain 0.9 -niter 1000000 -major-iteration-mode single`,
`-auto-mask 10 -auto-threshold 0.5 -auto-mask-nmiter 2` and `-j 16`.
Use `-parallel-gridding 3` on W alone and `-no-update-model-required` on
both imagers. Run the cut on nash, where its inputs are. Budget 1–2 h once staged. At roughly 5–7 min per image,
nine GeMClean images and one W reference take about 50–70 min.

## 4. Frozen measures and kill test

1. **Byte-identical off.** On P and J in both modes, compare the pre-change
   and proposed builds with identical build settings, inputs and output
   names. Run R and F separately. Require identical file sets and SHA-256
   of every FITS file and `mask.json` for each pair. Any difference blocks
   the change.
2. **Oracle.** On every fixture pair C/W require [#541's X1, X3, F1 and
   F2](results/major-single-541/score.py). The mask finishing iteration
   must match, major counts differ by at most one and total model flux by
   at most 1% of W. For **every** truth point ≥ 200σ, require the absolute
   difference in model flux in a 6-pixel-radius disc of N pixels to be
   ≤ 0.02 `|F_W|` + 3σ√(2N/Ω), where F_W is W's model flux in that disc.
   Use W's inner two-thirds residual σ = 1.4826 MAD and restoring beam
   area Ω in pixels. In [#541 §5](major-single-541.md) the total flux
   passed while one or two of 200 apertures failed.

   Check C's final residual in the plain and joined unit tests against
   a fresh measurement of its final model, pixel by pixel with `to_bits`
   at the same output precision.

   On T2 require the same iteration and total flux bounds. Use
   [imgdiff](results/cubical-oracle/imgdiff.py) on the MFS products within
   0.95° of centre. Define σ there as 1.4826 times the residual MAD.
   Require rms of the restored difference ≤ 0.10 σ_W, and both σ and
   restored peak within 1% of W. Sum model flux over the whole plane. Score
   every C repeat and report R/W and F/W alongside. A failed C run,
   non-finite product or missed bound kills the proposal before speed counts.
3. **Cost.** On nash (Linux, 36 cores, an exclusive host lock, nice 19,
   indicative cut timings, after the cpu-430 chain), run R F C, F C R and C R F,
   all at `-j 16`. Run W once there for quality. Use the same release build for R, F and C. Sum process
   user + kernel CPU seconds across the minor stages including setup,
   resyncs, model updates and diagnostics, excluding the major visibility
   calculation. Record whole-image CPU, wall and peak working set too.
   Count every full working-map rebuild once across channels, including
   stage and diagnostic calls omitted by `Resyncs::total()`. Record causes,
   CPU per rebuild and exact major residual calls separately.
4. **Decision.** Missing input, oracle or control evidence leaves the
   test **undecided**. The proposal **survives** only if 1–2 pass, C has
   zero in-loop resyncs and fewer full rebuilds than F in each round, and
   the median of the three paired deconvolution CPU ratios is ≤ 0.50
   for C/R and ≤ 0.90 for C/F. Otherwise it is **killed**. Record a cost
   miss as a null even if C beats R.

## 5. Estimates before the test

The #430 receipt `e00bcb7b:research/results/cpu-430/receipts/attrib-P-M.json`
records five cycles on image 1, 506 `tau` and four threshold resyncs,
134.49 s resync wall and 4.28 s minor wall.

- **Count.** If F follows [W's five stage lengths](results/caracal-compare-430/R0s/fair/r1-split/Q-image-1.log)
  (318, 3,669, 4,760, 8,786 and 20,002 picks), its 2,000-step interval
  alone gives 17 periodic rebuilds. Expect C to have **zero** in-loop
  triggers and **about five** full rebuilds for cycle diagnostics (about
  15 over three similar images). The five exact major updates are separate.
- **CPU.** Use 134.49 / 510 ≈ 0.26 s per reported trigger as a rough
  rebuild cost. Allow 30 s wall for candidate work, using W's 30.89 s
  deconvolution wall on image 1 only as a scale. At R's profiled 14.4
  busy cores, (30 + 5 × 0.26) × 14.4 gives **about 450 CPU-s** for C's
  deconvolution on image 1, or roughly 1,350 CPU-s across three similar
  images. Candidate counts, scan cost, occupancy and the saving over F
  are unknown. The estimate assumes no saving per rebuild.

## Step 1: the existing option alone (dated 2026-12-23, before any run)

Owner, 2026-12-23: test the existing `-fast-subminor` before any new code. So
the plan is split in two. Step 1 below is frozen now. Arm C and step 2 wait
until Gijs has seen step 1's result and said yes; no code is written for C
before then.

- **Arms.** R, F and W from section 3, with no new code. R and F use one
  release build of `main` at a recorded commit.
- **Cut and settings.** T2 from section 3 (R0s image 1 alone, its input
  checks, held-out flags, 4096² at 2″, three joined channels, `-j 16`).
  No fixture runs, because #541 has already run them for F.
- **Host and order.** On nash after the cpu-430 chain, under an exclusive
  heavy-lock hold, nice 19. Three rounds R F, F R, R F, then W once.
  About an hour.
- **Image rule.** Apply section 4.2's T2 bounds to F against W:
  - the mask-finishing iteration matches;
  - major counts differ by at most one;
  - total model flux is within 1% of W;
  - within 0.95° of centre, the restored-difference rms is ≤ 0.10 σ_W, and
    σ and the restored peak are within 1% of W.

  Report R against W on the same measures. Any failed F run or missed bound
  makes the F result `fails the image bounds`.
- **Cost, reported and not gated.** Per round and as the median paired F/R
  ratio:
  - deconvolution CPU (section 4.3's definition), whole-image CPU, wall and
    peak RSS;
  - the resync counts by cause, and the full rebuilds.
- **What it decides.** Nothing about defaults. It gives Gijs the F numbers
  for deciding step 2. Whether F stands as a measured speed option at full
  size is for the batch run.

### Step 1 harness (dated 2026-12-23, before any T2 run)

[step1.py](results/compact-subminor-633/step1.py) and [chain.sh](results/compact-subminor-633/chain.sh)
run step 1 as frozen above. Choices the section leaves open, fixed here before the run:

- **Build.** `tools/wheel/build.py` of `main` 000d234f (as cpu-430: x86-64 baseline, runtime
  SIMD dispatch), one venv for R and F; commit, wheel and `.so` hashes in `venv/BUILD`.
- **Stage.** The input hashes against `input-check.json`'s list, a real copy
  (`cp -a`), the held-out flags with `heldout.py`, `sync`, one pre-read before the hold.
- **Arms.** R: R0s round 1's recorded argv with `-auto-mask-nmiter 2` written out (the
  default). F: R plus `-fast-subminor`. W: `q-fair.sh`'s image 1 plus
  `-no-update-model-required -auto-mask-nmiter 2`, WSClean 3.7 native SIF (as #430 Q-conv).
  All on node 1's 16 cores (`numactl` odd cores 5–35, `--membind=1`), measured by cpu-430's
  `sampler.py` on core 0; R and F with `SNEL_GEMCLEAN_TRACE` and `SNEL_WGRIDDER_TIMING`.
- **Deconvolution CPU.** cpu-430's `attrib.py` row `deconvolution (minor+resync)`: CPU from
  the end of each gridder call to that cycle's `cycle k: minor` mark (candidate set, minor
  loop, corrections, resyncs). Reported with an inclusive figure that adds `image (other)`
  (the work after the mark and before the next gridder call: model updates, diagnostics).
  W's figure is the CPU inside WSClean's `== Deconvolving` sections.
- **Full rebuilds.** The report's `work.full_scans`: every `Working::refresh_all` (each
  resync, mask set and stage start), once across channels. Candidate-set builds are not in it.
- **Validity.** A run counts when it exits 0 and the neighbour load outside node 1 averages
  ≤ 4 cores. A failed F run is recorded as a result and the hold goes on; a failed R1 stops it.
- **Plumbing smoke.** One F run at 1024² on cpu-430's smoke cut (#65's 300 s cut), under a
  shared hold, checks the argv, live trace lines and the attribution rows. It reads nothing.

## Step 1 result (measured, nash, 2026-12-23 21:50-22:20 SAST)

**F meets the image bounds.** So does R. This is an indicative timing on a cut, with no change to defaults.

- **Build:** `main` 000d234f; wheel SHA-256 `c11ff7c6f25b…`, `.so` `0ae5309eadd3…`
  ([BUILD](results/compact-subminor-633/receipts/BUILD)).
- **Input:** the input check equal on all 63 files
  ([input-check.json](results/compact-subminor-633/receipts/input-check.json)), 512 held-out channels.
- **Hold:** one exclusive hold, order R1 F1, F2 R2, R3 F3, then W. All seven runs ended rc 0 with a
  neighbour load of 0.27 cores.
- **Run root:** `nash:~/rang-data/outputs/20261223-compact-subminor-633/`.
- **Receipts:** [receipts/](results/compact-subminor-633/receipts/) (`step1.json`, `attrib-*.json`, `chain.log`).
- **Before the hold:** a plumbing smoke on the smoke cut (`smoke-F`) passed under a shared hold.

**Image bounds (section 4.2, against W)** are identical in all three rounds of each arm:

| Bound | F | R |
| --- | --- | --- |
| Mask-finishing iteration (W: 3) | 3, pass | 3, pass |
| Major cycles (W: 5) | 5, pass | 5, pass |
| Total model flux / W (within 1 %) | 1.00028, pass | 1.00138, pass |
| Restored-difference rms / σ_W (≤ 0.10) | 0.024, pass | 0.055, pass |
| σ / σ_W (within 1 %) | 0.99978, pass | 0.99903, pass |
| Restored peak / W (within 1 %) | 0.99996, pass | 0.99954, pass |

**Cost** (16 threads, node 1). F/R is the median of the three pairs, with the range in brackets.

| Measure | R (median) | F (median) | F/R | W (one run) |
| --- | ---: | ---: | ---: | ---: |
| Deconvolution CPU-s (minor + resync) | 2,043 | 294 | **0.144** (0.142-0.146) | 105 |
| Deconvolution CPU-s, inclusive (+ `image (other)`) | 2,132 | 396 | 0.184 (0.182-0.187) | 105 |
| Whole-image CPU-s | 3,751 | 1,975 | **0.527** (0.5265-0.5271) | 1,445 |
| Wall s | 304.9 | 190.6 | **0.625** (0.6251-0.6257) | 265.5 |
| Peak RSS GB | 12.35 | 12.31 | 0.993 (0.991-1.000) | 6.96 |
| Resyncs (drift / tau / every / threshold) | 0 / 506 / 0 / 4 | 0 / 0 / 18 / 1 | – | – |
| Full rebuilds (`work.full_scans`) | 520 | 35 | 0.067 | – |
| Resync wall s / minor wall s | 130.3 / 4.0 | 6.2 / 15.2 | – | WSClean deconvolution 30.8 s |
| Components | 42,513 | 39,549 | – | 37,535 iterations |

- **F removes the `tau` trigger.** All 506 `tau` resyncs are gone, as section 1 expected. The 18 periodic
  rebuilds that remain match section 5's estimate of 17.
- **Against W, on image 1 alone:**
  - F is faster in wall (0.72× W).
  - F uses 1.37 times W's CPU.
  - F's deconvolution uses 2.8 times W's CPU.
- **What it decides:** nothing about defaults (step 1's rule). These are the F numbers for Gijs's decision on
  step 2. Arm C would now have to save at least 10 % of F's 294 CPU-s of deconvolution (section 4.4's C/F ≤ 0.90).
  F already meets section 4.4's C/R ≤ 0.50 on its own (0.144).

### Step 1: where F's whole-image CPU goes (from the step 1 receipts, no new runs; added 2026-12-23 after the result)

- **Sources:** `receipts/attrib-full-*.json`, medians over F1-F3. The three runs agree within 3 %.
- **Measured:** each component's CPU-s. These come from `sampler.py`'s per-process CPU, split by the trace windows.
- **Measured in wall only:** the wgridder's parts (`SNEL_WGRIDDER_TIMING`) and the report's read, weights,
  PSF and write seconds.
- **Inferred:** where a CPU figure is split into parts, it is shared out in proportion to those walls. The PSF
  and residual split of gridding is shared out by call count.

| Part | F CPU-s | F wall s | How it is known | W CPU-s | W wall s |
| --- | ---: | ---: | --- | ---: | ---: |
| **Gridding (vis2dirty), all 21 calls** | **912** | 73.7 | measured | **563**, WSClean inversion incl. PSF and FFTs | 103 |
| – grid kernel | 413 | 33.2 | inferred from part walls | – | – |
| – FFT | 320 | 25.8 | inferred | – | – |
| – set-up, layout, values, scan | 106 | 8.5 | inferred | – | – |
| – screen (w-screens), zero, corrections | 76 | 6.1 | inferred | – | – |
| – of which the PSF (3 of 21 calls) | about 130 | – | inferred by call count; the PSF grid may differ in size | – | – |
| **Degridding / predict (dirty2vis), 15 calls (5 majors × 3 channels)** | **420** | 35.3 | measured | **748**, WSClean prediction | 103 |
| – degrid kernel | 240 | 19.9 | inferred | – | – |
| – set-up | 95 | 7.9 | inferred | – | – |
| – FFT | 51 | 4.3 | inferred | – | – |
| – screen, phases, zero | 35 | 2.9 | inferred | – | – |
| **Deconvolution** (minor + resync) | 294 | 24.6 | measured | 105 | 31.1 |
| Work between the `minor` mark and the next gridder call (`image (other)`: model updates, spectral fit, diagnostics) | 103 | 14.4 | measured | – | – |
| PSF fit and beams, excluding the gridder | 109 | 7.0 | measured | in the inversion | – |
| Read and weights | 100 | 20.3 | measured | 21, reorder (read and reorder) | 21.8 |
| – read / weights | about 26 / 69 | 5.2 / 14.0 | inferred from the report's walls | – | – |
| Restore and write | 32 | 14.4 | measured | 7 | 4.8 |
| **Total** | **1,975** | 190.6 | measured | **1,445** | 265.5 |

- **Outside deconvolution, F uses 1,681 CPU-s and W 1,340.** The gap of 341 is made up of three parts:
  - gridding at +349;
  - PSF, beams and the model work between cycles at +212;
  - read and weights at +79, and restore and write at +25.

  Degridding offsets them at −328.
- **F's gridding uses 1.6 times W's CPU in 0.72 times its wall.** F keeps 12.4 cores busy against W's 5.5.
  - Per call, vis2dirty takes 43 CPU-s and dirty2vis 28.
  - The kernel and the FFT are close in wall (33 s against 26 s). The FFT is the largest single item after
    the grid kernel.
- **W's split is less fine.** The log gives inversion, prediction, deconvolution, reorder and restore. Its
  inversion includes the PSF, weighting and FFTs, so the sub-rows have no W column. W's windows come from its
  stamped section markers. Its summary line gives inversion 113.7 s, prediction 92.4 s and deconvolution 30.8 s.

## Review (Claude, glacier, 2026-12-23)

- Timing moved from glacier to nash: speed figures come only from the fast
  Linux host (owner, 2026-12-19), and the T2 inputs are on nash.
- **Arm F alone may take most of the saving.** Section 1 says R0s runs without
  `-fast-subminor`, and #541's candidate loop already removes the `tau` trigger
  behind 1,612 of the 1,625 resyncs. #541 measured F as close to WSClean on
  simulated fixtures. It is not yet on `research/batch-list.md`. The F/R ratio
  here is therefore a result in its own right, and C/F is what decides #633.

## For the coordinator

After review and owner approval, retain every arm, hash, version, command,
run path, seed, timing and failed or null result with the measured verdict.
Keep raw products in ignored outputs and link compact receipts here.
A pass permits consideration for an opt-in merge only. At merge, mark the
option unmeasured at full size in the CHANGELOG and add both flags to its
[batch list](batch-list.md) entry. Leave any full-size claim to the batch
on `main` and any default change to Gijs.
