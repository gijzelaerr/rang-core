# #65's quality comparison repeated with matched settings: madmax flags and `-padding 1.3` (flux-gap-65-repeat)

Branch `flux-gap-65-repeat` from main `d2f04078`, 2026-12-10. A matched repeat of
#65's quality comparison ([selfcal-caracal-65.md](selfcal-caracal-65.md)):
rang's selfcal against CARACal's sequence (WSClean 3.7 + QuartiCal 0.2.7) on
#65's cut, with the two settings that [flux-gap-65.md](flux-gap-65.md) found
untranslated in #65's arm R now matched. This is a comparison with a
state-of-the-art tool, so the full protocol of AGENTS.md ("Claims") applies:
this note is frozen and committed before the harness and before any run. Later
changes are dated amendments, labelled post hoc for anything they could have
seen. **#65's frozen reading (LOSS) is not reopened** whatever this note finds.

**Status now (2026-12-10): measured. Frozen outcome: matched** (T1-T6 all hold; section 5 rule 2). With CARACal's madmax flags and WSClean's `-padding 1.3`, rang's selfcal gives CARACal's final image on #65's cut: Q3 1.0001, Q2 0.9997, Q1 1.0002. #65's LOSS (on #65's settings) is not reopened. Status at freeze: proposed, nothing run.

## 1. Already read (not blind)

The thresholds in section 5 are set knowing these numbers. Blind: every number
of this task's runs.

- **#65 round 1** (R against O\* = O-ws): Q1 1.004, Q2 1.033 (81.42 against
  78.82 µJy/beam), Q3 1.0376 over 23 sources.
- **flux-gap-65** (2026-12-07): on the fixed set S23, M0 1.0375, M1 0.998, median
  ΔF +123 µJy against a blank null of [−114, +105] µJy. About 0.4 % of Q3 is
  calibration, about 2.2-2.7 % the imager.
- **selfcal-madflags** (2026-12-09, [selfcal-madflags.md](selfcal-madflags.md)):
  `selfcal.solver_flags: {mode: quartical}` gives QuartiCal's mad flags
  (Jaccard 0.992). Its arm R+ (GeMClean at the fixed weight-grid padding 1.2)
  against O\*: Q1 0.99994, Q2 1.014, Q3 1.0212, M1 1.0003. Against Xg (O-ws's own
  gains and flags, imaged by GeMClean at 1.2): M0 0.99998, M1 1.0001, median ΔF
  −0.05 µJy against [−1.7, +1.6], blank ΔF robust sd 3.3 µJy, rms 79.905 against
  79.911 µJy/beam.
- **flux-gap-2** (2026-12-09, flux-gap-65 follow-up 2): the imager part is
  WSClean's `-padding 1.3`, which sizes its Briggs weight grid; GeMClean's was
  fixed at 1.2. GeMClean with `-padding 1.3` (g13) against O\* on O-ws's MS:
  M0 1.0003, M1 0.9994, median ΔF +4.0 µJy against [−3.4, +2.8], blank ΔF
  robust sd 7.2 µJy, rms 78.81 against 78.82 µJy/beam, Theil-Sen b interval
  [−0.002, +0.0004]. Unmatched (Xg against O\*): M0 1.022, median ΔF +92 µJy,
  blank sd 211 µJy, rms 79.91 against 78.82.
- **flux.py's H1/H2 label is not used to decide here.** Its null I_null is the
  spread of blank-position differences, so it narrows as the two images agree:
  g13 against O\* read "H2-additive (t_R)" at +4.0 µJy against ±3 µJy, and
  selfcal-madflags' F2 read "open" at +3.4 µJy against ±2 µJy. Both are
  deconvolution differences of a few µJy, 30 times below #65's gap. The test
  gets harder the better the match, so it cannot be the criterion for a match.
  Section 5 uses absolute tolerances instead, and reports the label.
- **Correction (flux-gap-2 finding 1):** #65's O arm never used w-stacking.
  WSClean 3.7's default gridder is wgridder, and `-nwlayers-factor 3` acts only
  with `-gridder wstacking`. The O arm here runs #65's argv unchanged, so it
  uses wgridder at WSClean's default accuracy 1e-4, as #65's O-ws did. The
  correction is added to #65's section 3 with this note.

## 2. Hypothesis

**H.** With CARACal's madmax flags (`selfcal.solver_flags: {mode: quartical}`)
and WSClean's weight-grid padding (`-padding 1.3`) in arm R, rang's selfcal
gives the same final image as CARACal's sequence on #65's cut, within the
deconvolution differences that flux-gap-2 measured between GeMClean and WSClean
on one calibrated MS: Q3 (M0) within 0.5 % of 1, the same residual rms within
0.5 %, and no source-tied flux beyond 10 µJy.

Not claimed: anything about time (the runs share nash and are not pinned; their
walls are reported as indicative only, and #65's tier-1 timing is a separate
task); other fields, bands or settings; which arm is closer to the true flux
(no catalogue decides that here).

## 3. Data, arms and oracle

- **Cut:** #65's base (`~/rang-data/outputs/20261205-selfcal-caracal-65/base.ms`
  on nash, read only), copied into this task's run root
  `~/rang-data/outputs/20261210-flux-gap-65-repeat/` and checked against
  `base.ms.manifest.json` (SHA-256 of DATA, FLAG, WEIGHT_SPECTRUM) with
  flux-gap-65's `verify_base.py` before use. Each arm runs on a fresh writable
  copy with #65's held-out channels B flagged (#65's `prep.py arm`). Held-out
  set, solution intervals and image settings as #65 section 2.
- **Arm R+ (`c1-Rp`):** `rang-core selfcal` with `rang-cut-repeat.yaml`: #65's
  `rang-cut.yaml` (unchanged otherwise) plus
  `selfcal.solver_flags: {mode: quartical, sigma: 10, global_sigma: 10}` (as
  selfcal-madflags) and `image.extra_args: [-no-mf-weighting, -padding, "1.3"]`.
  `image.extra_args` goes to every GeMClean call of the selfcal (rounds 1, 2 and
  the final image). The venv is built on nash from this branch (main `d2f04078`
  plus this note and the harness), with flux-gap-65's `build.sh`.
- **Arm O\* (`c1-Ows`), the oracle:** CARACal `8f7bb363`'s sequence by hand with
  WSClean 3.7 (the KERN build in `rang-o-casa_6.7.6.14.sif`) and QuartiCal 0.2.7
  (`rang-formats-oracle_20261030.sif`), as built on nash: flux-gap-65's
  `oracle_arm.sh` with `ws` and QuartiCal layout L1, #65's argv unchanged
  (`-padding 1.3`, `-nwlayers-factor 3`, no gridder flag, so wgridder; QuartiCal
  `mad_flags` 10, 10; `output.flags true`).
- **Seeds and determinism:** flux.py's blank positions and bootstraps use seed
  6566 (flux-gap-65 section 4); #65's held-out split is fixed (c mod 8). Neither
  arm has a random input. GeMClean, WSClean and QuartiCal threads need not
  repeat bit for bit.
- **Threads and holds:** 16 threads per arm, as #65. Every job runs under
  nash's `heavy_lock.py run --slots N --mem G` (normal priority) with
  `nice -n 19 ionice -c3`, not pinned: R+ in a 16-slot hold at 48 GB (it peaked
  at 30 GB in selfcal-madflags), O\* 16 slots at 96 GB (peak 87-91 GB in #65 and
  flux-gap-65), the scoring 16 slots at 12 GB (peak 4.9 GB), the build 8 slots at
  8 GB. The arms run one after the other.
- **References copied into the run root** (read only, for the reported
  diagnostics of section 6): flux-gap-65's O-ws final MFS images (reproduction
  of O\*), flux-gap-2's g13 final MFS images (GeMClean `-padding 1.3` on O-ws's
  calibrated MS; replaced by Xg13, amendment 1).

## 4. Measures

The same code as before, unchanged: #65's `score_all.sh` and `score.py`
(flux-gap-65's parameterised copies) and flux-gap-65's `flux.py pair`, with R+
as the first (R) prefix and O\* as the second.

- **Q1, Q2, Q3:** #65 section 5, by `score_all.sh cut1 cut c1-Rp c1-Ows`
  (check C1, Q1's held-out excess E_R / E_O\*, Q2 robust rms ratio, Q3 median
  aperture ratio over the sources that pass #65's 10σ rule against this O\*).
- **On S23** (flux-gap-65's fixed 23 sources, by position from #65's
  `final-vs-Ows.json`): M0 (median R / O\* of #65's aperture flux), M1 (median
  model-flux ratio), M4's Theil-Sen b with its 95 % bootstrap interval, the
  median ΔF = F_R − F_O\* in µJy, and M3's blank-position null: 400 blank
  positions, seed 6566, their ΔF robust sd and I_null. M2's terms (t_C, t_R,
  t_B) and flux.py's label are reported.
- **Q3 against M0.** #65's Q3 re-applies its 10σ cut against the new O\*, and
  source 23's peak is within 2 % of that cut, so Q3's set can differ from S23.
  **The decision quantity for flux is M0 on S23**; #65's Q3 is used only for
  #65's own words (rule 3 below) and is reported.
- **Arm validity (V):** (a) every GeMClean argv of R+ (`image-report.json` of
  round 1, round 2 and the final image) contains `-padding 1.3`; (b) R+'s
  `selfcal/summary.json` records `solver_flags` with `mode: quartical` in both
  rounds; (c) both arms exit with rc 0.
- **Reported, not gated:** F1, the Jaccard of the A cells flagged by each arm's
  selfcal (selfcal-madflags' `f1.py`, cumulative, amendment 1 of that note);
  dynamic range; the walls and peaks of each arm (indicative, shared host).

## 5. Tolerances and decision rule (frozen)

Read once, after both arms and the scoring have ended. Tolerances, each set
between flux-gap-2's matched pair (g13 against O\*) and the unmatched one (Xg
against O\*), and between selfcal-madflags' R+ at 1.2 and #65's R:

| | Measure | Tolerance | Matched before (g13 / R+ vs Xg) | Unmatched before (Xg vs O\* / R+ 1.2 vs O\*) |
| --- | --- | --- | --- | --- |
| T1 | M0 on S23 | \|M0 − 1\| ≤ 0.005 | 1.0003 / 0.99998 | 1.022 / 1.021 |
| T2 | Q2 = rms R+ / O\* | \|Q2 − 1\| ≤ 0.005 | 0.9999 / 0.9999 | 1.014 / 1.014 |
| T3 | median ΔF on S23 | \|ΔF\| ≤ 10 µJy | +4.0 / −0.05 µJy | +92 / +88 µJy |
| T4 | blank ΔF robust sd | ≤ 20 µJy | 7.2 / 3.3 µJy | 211 / 212 µJy |
| T5 | flux scale | \|M1 − 1\| ≤ 0.005 and b's 95 % interval inside [−0.02, +0.02] | 0.9994 / 1.0001 | 0.998 / 1.0003 |
| T6 | Q1 = E_R / E_O\* | \|Q1 − 1\| ≤ 0.02 | – / – | 1.004 (#65) / 0.99994 |

Outcomes:

1. **Not read:** V fails (an arm's rc ≠ 0, an argv without `-padding 1.3`, or
   no `solver_flags` record in a round); C1 fails for either arm; flux.py's K1
   fails (> 1e-9); fewer than 200 blank positions are accepted; or Q1's
   validity (E < E_N in both arms) fails. The reason is reported.
2. **Matched:** T1 to T6 all hold. rang's selfcal with CARACal's settings gives
   CARACal's image on this cut, to the level of deconvolution differences.
3. **Partial:** not matched by rule 2, but #65's own quality words hold: Q1 and
   Q2 within 20 % (≤ 1.20), and both #65's Q3 and M0 on S23 within 2 % of 1. The
   tolerances that fail are named with their values.
4. **Not matched:** neither 2 nor 3.

The outcome is about quality only. **#65's LOSS stands**: it was read on #65's
settings, and its timing was tier 2. A repeat of #65's decision with timing is a
separate task (tier 1, exclusive hold).

## 6. Reported diagnostics (not gated)

- **Reproduction of O\*:** this task's O\* against flux-gap-65's O-ws images
  (`flux.py pair`, and Q2 ratio): expected within flux-gap-65's
  "reproduced" words (rms within 1 %, per-source robust scatter ≤ 56 µJy). If not,
  the departure is reported; it does not change the reading.
- **Calibration only:** R+ against g13 (GeMClean `-padding 1.3` with
  QuartiCal's gains and flags), `flux.py pair`: what remains when the imager and
  its settings are the same.
- **F1:** the flags of R+ against O\*'s (Jaccard; selfcal-madflags gave 0.992).

## 7. Stages and stop rules

1. Commit this note (frozen) and the dated correction to #65 section 3; push the
   branch.
2. Commit the harness (`results/flux-gap-65-repeat/`: the configuration, the
   chain, the validity check), push, and check the configuration with
   `rang-core config check` on nash before the arm.
3. On nash, in a worktree at the pushed commit: build the venv, copy and check
   the base, copy the reference images, run R+ then O\*, check V, F1, score
   (`score_all.sh`), then the flux pairs. A DONE or FAILED marker in the run root.
4. Single read by section 5. A result section here, compact receipts in
   `results/flux-gap-65-repeat/runs/`, and tool-timings rows (host nash).

Stop rules: run root under 200 GB (base 21 GB, two run MS of about 50 GB, the
score MS of about 25 GB); `quota -s` before the copies (quota 10,240 G). An arm
that fails twice ends the task with what ran. The run MS copies are deleted
only after F1 and the scoring have read them.

## Amendment 1 (2026-12-10, before any run; not post hoc)

Section 6's "calibration only" diagnostic named flux-gap-2's g13 images, which
were deleted with flux-gap-2's run root after its merge. It is replaced, before
any run of this task: **Xg13** is GeMClean with R+'s final-image argv (from R+'s
`summary.json`, only `-name` and the MS changed; it carries `-padding 1.3`) on
this task's O\* run MS (QuartiCal's round-2 CORRECTED_DATA and flags), as
flux-gap-65's `cross.sh` made Xg (`results/flux-gap-65-repeat/xg13.sh`, a
16-slot hold at 20 GB). Pairs, reported only: R+ against Xg13 (calibration
only, same imager and settings) and Xg13 against O\* (imager only, same
calibration). Nothing in section 5 changes.

## Measured result (2026-12-10, nash; read once by section 5)

**Frozen outcome: matched.** Every tolerance holds, with margins of 3x or more:

| | Measure | Tolerance | Value | Result |
| --- | --- | --- | ---: | --- |
| T1 | M0 on S23 | \|M0 − 1\| ≤ 0.005 | **1.00011** | holds |
| T2 | Q2 = rms R+ / O\* | \|Q2 − 1\| ≤ 0.005 | **0.99969** (78.800 / 78.824 µJy/beam) | holds |
| T3 | median ΔF on S23 | ≤ 10 µJy | **+1.50 µJy** | holds |
| T4 | blank ΔF robust sd | ≤ 20 µJy | **7.11 µJy** (400 blanks) | holds |
| T5 | M1; Theil-Sen b 95 % | ±0.005; inside ±0.02 | **0.99932**; b −0.0001 (−0.0016, +0.0005) | holds |
| T6 | Q1 = E_R / E_O\* | \|Q1 − 1\| ≤ 0.02 | **1.0002** (8.1758e-5 / 8.1742e-5 Jy/beam) | holds |

Not-read checks all pass: V (all three GeMClean argvs carry `-padding 1.3`;
`solver_flags` `quartical` in both rounds, 422,607 and 13,925 cells added), C1
(median relative difference 2.2e-8 for both arms, 126 of 126 intervals rebuilt),
K1 2.0e-16, 400 blank positions accepted, Q1 valid (E < E_N in both arms: R+
8.176e-5 < 8.663e-5, O\* 8.174e-5 < 8.672e-5; T 1.920e-5 Jy/beam).

**#65's own measures** (`score_all.sh`, `runs/score/cut1/final.json`): Q1 1.0002,
Q2 0.9997, **Q3 1.0001** over 23 sources (the same 23 as S23), robust scatter
0.0014 (was 0.057 in #65), peak ratio 0.9993, dynamic range ratio 0.9996.
By #65's words all three are comparable. flux.py's label (reported only,
section 1): **H1** (ΔF +1.50 against I_null [−3.47, +3.53] µJy; M2 terms t_C
−1.3, t_R +4.9, t_B −1.2 µJy).

From #65 to here, Q3 went 1.0376 (#65) → 1.0212 (madmax flags, padding 1.2) →
1.0001 (both), and Q2 1.033 → 1.014 → 0.9997.

**Diagnostics (section 6 and amendment 1, reported only; `runs/res/`):**

| Pair | What differs | M0 | M1 | median ΔF / I_null (µJy) | blank sd (µJy) | rms (µJy/beam) | flux.py |
| --- | --- | ---: | ---: | --- | ---: | --- | --- |
| R+ vs O\* | the comparison | 1.00011 | 0.99932 | +1.50 / [−3.47, +3.53] | 7.11 | 78.800 / 78.824 | H1 |
| R+ vs Xg13 | calibration only (rang vs QuartiCal), both GeMClean at 1.3 | 0.99993 | 1.00001 | −0.48 / [−1.52, +2.18] | 3.57 | 78.800 / 78.813 | H1 |
| Xg13 vs O\* | imager only (GeMClean vs WSClean), QuartiCal's calibration | 1.00033 | 0.99941 | +4.01 / [−4.08, +2.98] | 7.08 | 78.813 / 78.824 | H2-additive (t_R) |
| O\* vs flux-gap-65's O-ws | reproduction of the oracle | 0.99989 | 1.00001 | −0.57 / [−0.49, +1.10] | 1.61 | 78.824 / 78.823 | H2-additive (t_R) |

- **Reproduction of O\*: reproduced** by flux-gap-65's words: Q2 1.000009, peak
  0.99998, #65's Q3 0.99989, per-source ΔF robust scatter 0.80 µJy (limit 56);
  the largest single-source change is 1.45 %, as flux-gap-65 saw (1.4 %).
  WSClean's and QuartiCal's threads do not repeat bit for bit.
- **Xg13 vs O\*** repeats flux-gap-2's g13 vs O\* (M0 1.0003, +4.0 µJy against
  ±3 µJy) to 0.04 µJy: the GeMClean-WSClean deconvolution difference at matched
  settings, which flux.py's narrow null labels H2-additive, as section 1 expected.
  The O\* rerun against the earlier O-ws gets the same label at −0.57 µJy.
- **R+ vs Xg13:** rang's selfcal gains and flags give QuartiCal's calibrated image
  to −0.5 µJy per source and rms 78.800 against 78.813.
- **F1** (`runs/res/f1.json`): Jaccard **0.9934** ("same flags"); A cells flagged
  by selfcal R+ 436,532 (0.2566 %), O\* 435,613 (0.2560 %), both 434,619.

**Runs** (nash, shared holds, normal priority, nice 19 / ionice -c3, not pinned;
run root `~/rang-data/outputs/20261210-flux-gap-65-repeat/`; harness at
`ca514b2c`; venv `~/Build/tmp/20261210-flux-gap-65-repeat/venv` from the same
commit). Indicative walls only (section 2), not a timing comparison:

| Step | Wall | Peak RSS | Note |
| --- | ---: | ---: | --- |
| venv build (`build.sh`, shared 8) | 396 s | 1.7 GB | |
| stage: base copy + check, reference images (shared 1) | 204 s | 0.1 GB | DATA/FLAG/WEIGHT_SPECTRUM equal the manifest; every file equals #65's base |
| arm R+ (`rang-core selfcal`, shared 16) | 2,117 s | 31.0 GB | images 313, 320, 319 s; Sd solves incl. flag pass 326, 316 s (pass 14.5 s per round); applies 356, 136 s; neighbour cores mean 4.5 |
| arm O\* (WSClean 3.7 + QuartiCal L1, shared 16) | 2,525 s | 87.5 GB | images 553, 537, 539 s; solves 446, 451 s; neighbour cores mean 4.5 |
| F1 (`f1.py`, shared 2) | 40 s | 0.3 GB | |
| #65 scoring (`score_all.sh`, shared 16) | 1,464 s | 4.9 GB | |
| flux pairs (`flux.py pair`, shared 4) | 15 s each | 1.7 GB | |
| Xg13 (GeMClean, shared 16) | 337 s | 14.1 GB | |

R+'s wall is 0.84 times O\*'s here, at 0.35 times the memory; single runs on a
shared host, so this is no timing reading (#65's tier 1 is a separate task).

**Reading.** H holds on this cut: with CARACal's madmax flags and WSClean's
weight-grid padding, rang's selfcal gives CARACal's final image, to the level of
the deconvolution difference between GeMClean and WSClean on one calibrated MS
(a few µJy per source, 0.03 % in M0). #65's Q3 gap (3.8 %) was two untranslated
settings, not a calibration or imager defect. #65's LOSS stands as read on its
settings; the quality part of #65's question is now matched, and its timing part
waits for a tier-1 repeat.

**For the coordinator.** (1) `selfcal.solver_flags` stays off by default and
GeMClean's default padding stays 1.2: making either CARACal's default is an owner
decision (#436 for the flags); a first-class `image.padding` key would save the
`extra_args` (flux-gap-2, proposed). (2) #65's tier-1 timing repeat can now use
this matched configuration (`results/flux-gap-65-repeat/rang-cut-repeat.yaml`).
(3) Kept on nash (159 GB, `~/rang-data/outputs/20261210-flux-gap-65-repeat/`):
base copy (21 GB), both run MSs (about 50 GB each), the score MS, all images.
All of it can be deleted after the merge; the receipts are in
`results/flux-gap-65-repeat/runs/`. The venv
`~/Build/tmp/20261210-flux-gap-65-repeat/` and the nash worktree
`~/Worktrees/rang/flux-gap-65-repeat` go with the branch.
