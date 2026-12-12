# Evaluation ladder and the truth scorecard (2026-12-12)

Branch `eval-ladder`. Owner, 2026-12-12: "Our progress of this agentic software factory is too
slow. [...] We now often need to wait hours and hours for a full imaging or pipeline run and then
compare the eventual changes. Can't we chop the process and testing in smaller parts, iterate and
evaluate at a smaller scale and only every few larger steps do a full comparison run [...]?" He
agreed the same day to the rule change of section 3 and to the test of sections 4 to 9.

**Status: proposed.** Sections 1 to 9 are frozen in this commit, before any scorecard code. Nothing
here is built or measured. Results go under section 10; later changes are dated amendments,
labelled post hoc for results they could have seen.

## 1. Where the hours go (survey of `research/tool-timings.md`, 2026-12-12)

- Engineering is not slow: 188 merges since 2026-12-05 on byte-identical outputs and the quick
  check. `dev-smoke` answers in about 8 min (479 s, nash, 8 shared slots), `dev-cal` calibrate in
  about 510 s.
- 28 timing rows dated 2026-12-06 to 12-12 hold a run of an hour or more: about 117 h, counting
  the longest run of each row (a lower bound: most rows hold several arms). Release gates 67 h
  (S band 33.6, 20.3, 11.4 h); quality and oracle arms on real data 37 h (wide-mask 3.0, #65
  selfcal 2.7, warm start 2.4 h); training, full-size profiles and the rest 13 h.
- Most of those quality arms read null or negative under their frozen rule: warm start, wide-mask
  (four arms), coarse-scales, mask-scales, scale-choice, the masked rerun, cal-avg-flag.
- Quick checks in fresh worktrees: 21-30 min against 5-7 min warm, about 15 of them on
  2026-12-11 and 12-12. sccache was measured null on 2026-11-13 (`speedup-tools.md`).

## 2. The gap

Byte-identity is the only quick verdict, and it says "same" or "not same". A change that should
alter results has no quick verdict: `dev-smoke`'s target has no field source, and deconvolved
images of `dev-smoke-sky` cannot be compared at the clean's own stop (a 7.6e-7 change moves the
restored image by 1.75 sigma, `dev-smoke-source.md` section 10). So a quality idea goes straight
to arms of 1-3 h on real data.

## 3. The ladder, and the rule change

| Tier | Answers in | What | Verdict | State |
| --- | --- | --- | --- | --- |
| T0 | seconds to minutes | unit and kernel tests, `gemclean -replay` | pass / fail | exists |
| T1 | under 10 min | quick check: gain-hash and output-hash gates | same / not same | exists |
| T1s | under 10 min an arm | **the scorecard**: one stage on simulated truth, scored | better / worse / no change, against truth | this note |
| T2 | 1-2 h | a real cut against its oracle (`dev-img-3k`, #65's cut, an ESO 137-006 cut); dev fixtures for bytes and times | the frozen rule of the change's note, on the cut | exists, per task |
| T3 | a night to days | the batch run on `main`; release gates | the frozen rule, full size | batch run: proposed here |

Rule change (owner, 2026-12-12), for the Claims section of `AGENTS.md`:

- Scientific work still freezes a proposal note with a tolerance and an oracle before its code.
- It merges **behind an option, off by default, byte-identical off**, on T1s and T2 evidence: the
  frozen rule read on a cut that runs in an hour or two. The merge makes no claim; the CHANGELOG
  says the option is unmeasured at full size.
- The option joins the **batch list** (`research/batch-list.md`: option, note, cut result).
- The **batch run** compares `main`'s defaults with `main` plus every listed option on a fixed
  set of full-size runs, weekly on nash. Better under the options' frozen rules: the claim is
  recorded and the defaults go to the owner. Worse: the list is bisected by halves. A change of
  `main`'s own results since the last batch run is bisected over the merges between them.
- Release gates are unchanged.

The scorecard is a screen: a "worse" stops an idea before T2, a "better" or "no change" only
earns T2. It never supports a claim. The record so far includes ideas that passed a simulated sky
and failed on real data (`mask-scales.md`; `coarse-scales.md` rule 1 against rule 2), and a
simulation that did not reproduce a real excess (`gate3c-attrib.md` section 11).

Not built here: the batch runner and its fixed set (a follow-up for the coordinator; issue to
file), and a warm-worktree pool.

## 4. Hypothesis

A per-stage scorecard on simulated truth, at under 10 min an arm, gives the verdict "worse" for
at least half of a held-out set of options that read negative on real data, and for none that
read positive.

Not claimed: that a simulated "better" predicts a real one; any image or calibration quality
statement about rang; any speed statement beyond the cut timing of an arm.

## 5. Fixture

`a1-mid`: A1's full design (`research/a1-simtruth.md`: 64 antennas, 256 channels, 856-1712 MHz,
sky of 40 points, 5 Gaussians and an arc, RFI with a known mask, known Jones terms, thermal
noise), every scan cut to its first 8 integrations:

```
python -m rang.simtruth_ms generate full OUT --max-per-scan 8 --seeds 20261106,20261107,20261108,<noise>
```

Four noise seeds: 20261109 (A1's), 20261209, 20261210, 20261211. Jones, sky and RFI seeds are
A1 full's. No primary beam, smearing or direction-dependent effect (A1's list of what is not
simulated).

Configuration: the tutorial's chain (`examples/ms-to-image/config.yaml`: K, G, B, Gsec, F in
Stokes I, `refant: m000`), with the image section replaced by: 2,400² at 1.5″, Briggs 0,
multiscale, `auto_mask: 5`, `auto_threshold: 3`, `mgain: 0.8`, 4 channels out joined with a
2-term fit. The exact file is committed with the tool and is not changed after the first
held-out arm.

## 6. Stages in isolation

Per seed, `main`'s defaults run the chain once (flag, calibrate, apply, image): the **control**.
The MS and run directory after each stage are kept. An arm reruns one stage from the control's
state before that stage, and is scored on that stage's product. So an image arm costs one image,
not a chain. Selfcal arms start from the control's applied MS.

## 7. Measures (primary; everything else is reported, not read)

| Stage | Measure | Definition | Tolerance |
| --- | --- | --- | --- |
| flag | R5 | recall on the truth mask `above_5sigma`, calibrator fields and target | 0.01 |
| flag | FPR | flagged fraction of cells outside the truth mask `any` | 0.01 |
| image, selfcal | E | rms over the image of restored − truth ⊛ restoring beam, where each component's flux is its mean over the channels weighted by the unflagged visibilities per channel | 2 % of the control's E |
| image, selfcal | B | \|median(S_peak / S_true) − 1\| over the point components above 50 control residual sigma and 60″ from any Gaussian component | 0.005 |

Verdict of an arm on a measure, from the four paired differences arm − control (one per seed):
**worse** when all four have the worsening sign and their mean exceeds the tolerance; **better**
the mirror image; else **no change**. An arm is **killed** when any primary measure of its stage
reads worse. A run that fails or diverges (exit code not 0, or a non-finite image) reads worse.

## 8. Arms

Development (may be looked at while the tool is written):

| Arm | Stage | Setting against the control | Recorded on real data | Must read |
| --- | --- | --- | --- | --- |
| K1 | image | `nmiter: 1` | first principles: one major cycle is too shallow | killed |
| I1 | image | `extra_args: [-multiscale-double]` | f32 against f64: rounding level (`speed-research-2.md` section 7) | not killed |
| I4 | image | `auto_mask: 4`, `extra_args: [-no-negative]` | wide-mask M4: diverges (`wide-mask.md` section 3) | killed |

If a development arm misreads, the measures of section 7 may be amended once, dated, before any
held-out arm runs. If it still misreads, the outcome is N and no held-out arm runs.

Held-out (run once, after the tool and section 7 are final):

| Arm | Stage | Setting against the control | Recorded on real data | Label |
| --- | --- | --- | --- | --- |
| I2 | image | control's own breizorro mask as `fits_mask`, with `-fits-mask-scales`, against the same mask without it | mask-scales: residual rms 1.23x on ESO 137-006, no default (`mask-scales.md`) | negative |
| I3 | image | `fits_mask`: a breizorro mask (threshold 4) of the control's image, no automatic mask | wide-mask M1: residual rms 1.26x inside 10′, compact peaks off 1.6-1.8 % (`wide-mask.md`) | negative |
| S2 | selfcal | two Sp rounds with `cleanmask_method: [wsclean, breizorro]`, against the same rounds with `[wsclean]` | masked ESO rerun: rms 21.13 against 19.79 µJy, negative (`eso137-masked-rerun.md`) | negative |
| C1 | flag | `flag.calibrator_model.mode: smooth` | cal-avg-flag: null, loses antenna-local RFI (`cal-avg-flag.md` section 8) | negative |
| S1 | selfcal | one Sd round, `solver_flags.mode: quartical`, against `off` | madflags: Q1 1.004 -> 0.99994, matched (`flux-gap-65-repeat.md`) | positive |

Reported, not read (no clear real label): `-padding 1.3` against 1.2; `data.write_weights`.

I2's control is I3's arm (the fixed mask without `-fits-mask-scales`), as in `mask-scales.md`.

## 9. Decision rule

- **A, adopt as a screen:** S1 is not killed, and at least two of I2, I3, S2, C1 are killed.
- **N, not useful as built:** S1 is killed, or fewer than two of the four are killed, or the
  development arms misread after one amendment.
- Either way the result is five arms on one simulated sky: indicative. Under A the scorecard
  joins `docs/agents/` as an optional step before T2, and every later T2 or T3 verdict of a
  change that was scored is added to a table in this note (prediction, real outcome), read again
  after ten rows.
- Cost, reported as a cut timing (glacier, shared slots): wall of the control chain per seed and
  of each arm. The bar "under 10 min an arm at 4 slots" is part of the hypothesis; an arm over it
  is reported and does not change A or N.

Under N nothing ships but this note, the tool as a research script, and the rule change of
section 3, which does not depend on the scorecard.

## Amendment A1 (2026-12-12, post hoc)

Written after the control and the development arms K1, I1 and I4 on seed 1 were read, before the
other seeds and before any held-out arm. It is the one amendment section 8 allows.

Seen on seed 1 (glacier, 4 shared slots; cut timings: generate 62 s, control chain 220 s, an
image arm 23-92 s):

- control image: residual sigma 112 µJy, E 139 µJy, median point flux 0.904 of truth at the peak
  pixel and 0.943 by a beam fit at the true position, deepest negative -66 sigma;
- K1 killed (E +67 %), I1 no change (E +2e-6), **I4 no change (E +0.9 %), a misreading**: its
  model holds 3.79 Jy against the control's 2.93 Jy and the truth's 3.33 Jy, and nothing diverges.

Cause, as far as seen: the image stage was not isolated. Section 6 gave image arms the control's
applied data, which carry the chain's calibration error (the truth's target-only term S is not
solved by the tutorial's chain; 6 % of the point flux is missing), so E is mostly calibration
artefacts common to arm and control.

Change: image arms and their base run on the target's **truth-calibrated** data.
`CORRECTED_DATA` of the target is `rang.simtruth.correct(DATA)` with the true Jones terms, on a
copy of the control's MS that keeps the control's flags; the base of K1, I1, I4 and I3 is the
image of that copy with the control's image settings (`controlT`), which also gives I3's mask
and B's sigma. Flag and selfcal arms are unchanged: they start from the pipeline's own state.
Measures, tolerances, arms and the decision rule are unchanged.

Settings completed on 2026-12-12 before any held-out arm ran (the configuration check asked for
them): S2 and its base take `cleanmask_thr: 5` for the `wsclean` images (the control's
`auto_mask`), and S2's breizorro masks take the recorded rerun's settings (6.5 sigma, dilate 2,
holes filled; `eso137-masked-rerun.md`).

Seen on the development arms after A1, four seeds (reading by section 7): K1 killed (E +316 %),
I1 no change (E +1.6e-5), I4 killed (E +7.3 %). The development arms read as section 8 requires,
so the held-out arms run. Also seen: `controlT`'s E is 47.6-47.9 µJy and its residual sigma
39.4-39.6 µJy on the four noise seeds, so the image is not noise-limited and the four seeds
are close to one draw: "every seed has the worsening sign" adds little to the tolerance. And
the truth image of section 7 is 3.3 % brighter than the multi-frequency image on points (per
output channel the beam-fit flux is 0.997-1.001 of truth): the channel mean weighted by
unflagged visibilities is not the imager's mean. That floor is common to arm and base; E is
kept as frozen.

## 10. Measured result

(none yet)

## For the coordinator

(written at hand-back)
