# Is #65's Q3 flux gap a flux difference or a property of the measure? (flux-gap-65)

Branch `flux-gap-65` from main `26f1d0fb`, 2026-12-07. Follow-up to
[selfcal-caracal-65.md](selfcal-caracal-65.md) (#65), whose round-1 reading is
a LOSS on quality alone: Q1 1.004 and Q2 1.033 comparable, Q3 (median
aperture-minus-annulus flux ratio R / O\*) 1.0376 over 23 sources against a 2 %
limit. The owner's goal: close that gap, so rang's selfcal is at least matched on
quality against CARACal's sequence (WSClean 3.7 + QuartiCal 0.2.7).

This note is frozen and committed before any rerun, script or image that
tests it. Later changes are dated amendments, labelled post hoc for anything
they could have seen. **#65's frozen reading is not reopened:** its LOSS stands
whatever this note finds. This note decides what the gap is, and whether rang needs a fix.

**Status now (2026-12-09): measured. Frozen outcome H2-additive (t_R), "not matched"; gap diagnosed, not closed.** The calibration part is traced to missing madmax flags (amendment 1). The imager part (about 2.2-2.7 %) is a settings mismatch, not a GeMClean defect: #65 gave WSClean `-padding 1.3` and GeMClean its fixed 1.2, and WSClean's padding sizes the Briggs weight grid (follow-up 2, 2026-12-09). Status at freeze: proposed, nothing rerun.

## 1. Already read (not blind)

- #65's per-source Q3 rows (`results/selfcal-caracal-65/runs/score/cut1/final-vs-Ows.json`,
  committed). Computed for this note from those rows, 2026-12-07, over the 23 used
  sources: the difference ΔF = F_R − F_O\* looks **additive, not proportional**. The
  median is +124 µJy (mean +110), the robust scatter 279 µJy, and the per-source values
  run from −249 to +667 µJy. A Theil-Sen fit ΔF = a + b·F_O\* gives a = +108 µJy,
  b = +0.0053. The aperture (radius 1.5 restoring-beam majors, beam 29.7″ × 11.4″,
  2″ pixels) covers about 16 beam areas. A zero-level difference of a few µJy/beam
  in the aperture is therefore a percent or more on a source of a few mJy, and 13 of
  the 23 sources are under 5 mJy.
- #65's post hoc (no receipt; images deleted): peaks within ±3 px, ratio 1.002;
  clean-model sums in 51 × 51 px boxes, ratio 0.998; beams agree to 0.1 %;
  mean MFS residual in the boxes 3.9e-5 (R) against 3.6e-5 Jy/beam (O\*).
- GeMClean's `-auto-mask` follows radler 76fe4474 (`core/src/gemclean/mask.rs`).
  The cut is `multiscale: false` in both arms. Negative CLEAN components limit
  ESO 137-006's dynamic range ([dr-limit.md](dr-limit.md)). On ESO 137, a breizorro
  mask made things worse ([eso137-masked-rerun.md](eso137-masked-rerun.md)), and
  `-no-negative` diverges in both GeMClean and WSClean (STATE). None of these is
  assumed to be the cause here.
- The thresholds below are set knowing the numbers above. Blind: every number of
  the rerun.

## 2. Hypotheses

- **H1 (measure).** The flux scales of R and O\* agree. Q3's 3.8 % comes from
  differences between the two residual images, and those differences do not
  depend on where the sources are: the same aperture estimator placed at blank
  positions shows R − O\* differences of the same size and sign. Q3, on sources of
  a few mJy, measures residual structure as much as flux.
- **H2 (real difference around sources).** R and O\* differ at the sources
  themselves. Either (H2-scale) the flux scale differs by more than 2 %, in the
  model or in the restoring, or (H2-additive) R carries extra flux around sources
  that blank positions do not show: uncleaned flux near sources, a different
  mask, negative components in or around the aperture, or different MFS
  weighting of the model or residual.

Not claimed: anything about time (#65's timing is not repeated here), other
fields or bands, or which arm is closer to the true flux (no catalogue decides
that here; section 4 M6).

## 3. Data and arms

- **Cut:** #65's base (`~/rang-data/outputs/20261205-selfcal-caracal-65/base.ms`
  on nash, read only). It is copied into this task's run root
  `~/rang-data/outputs/20261207-flux-gap-65/` and checked against its
  `base.ms.manifest.json` (SHA-256 of DATA, FLAG, WEIGHT_SPECTRUM) before use.
  Held-out channels, B flagging, solution intervals and image settings as in #65
  section 2.
- **Arm R:** #65's `rang-cut.yaml`, unchanged (`rounds: 2`), with a venv built
  on nash from this branch, which is main `26f1d0fb` plus this note. Since #65, main
  has gained sd-parallel, whose Sd solve was byte-identical on a one-round
  configuration of this cut, and other merges. So R is #65's arm by settings,
  and is checked against #65's numbers (section 5). It is not assumed bit-equal.
- **Arm O\* = O-ws:** #65's `oracle_arm.sh` with `ws` and layout L1, the same containers
  (`rang-o-casa_6.7.6.14.sif`, `rang-formats-oracle_20261030.sif`).
- **No mask arm.** CARACal's shipped `meerkat-continuum-defaults.yml` uses
  `cleanmask_method: wsclean` (`-auto-mask` 10, 6) for both images. rang's arm
  already has the same setting, implemented after radler. A breizorro or
  wider mask would be a setting a CARACal user does not get by default, so it is
  not a matched arm. It is considered only as a follow-up (section 6), with its
  own note.
- **Harness:** copies of #65's scripts in `results/flux-gap-65/`, with the run root
  and venv as parameters. Nothing is deleted until the read is done: run MS copies,
  stores, images, models and residuals are kept in the run root (ignored, on
  nash), and compact results go in `results/flux-gap-65/`. Not pinned with
  `taskset`, because timing is not measured here. Every job runs under
  `heavy_lock.py run --slots 16 --mem 96` (normal priority, one 16-slot job at a
  time), with `nice -n 19 ionice -c3`.
- **Fixed source set S23:** the 23 sources with `used: true` in #65's
  `final-vs-Ows.json` (by position), for every measure below. The 10σ rule is not
  re-applied: source 23's peak is within 2 % of the cut, and the set must not
  change between arms or measures.

## 4. Measures (frozen)

All are computed by one script, `results/flux-gap-65/flux.py`, the same code for
both arms, from each arm's final MFS files (`-MFS-image`, `-MFS-residual`,
`-MFS-model`, with the restoring beam from the image header). Ω is the restoring-beam
area in pixels. a = the aperture r ≤ 1.5 bmaj, and N its pixel count. ann = the
annulus 3-4 bmaj (as #65).

- **M0, #65's Q3, unchanged:** `score.py final` on the two final images, plus
  the median of R / O\* over S23.
- **M2, the decomposition of M0 per source:** F = t_C + t_R + t_B, with
  t_C = Σ_a (image − residual) / Ω (the restored model), t_R = Σ_a residual / Ω,
  and t_B = −median_ann(image) · N / Ω. The three terms must add to M0's flux to
  1e-9 relative per source (check K1); if not, M2 is not read.
- **M1, the model flux (the primary new flux measure):** the sum of the MFS model
  image within r ≤ 1.5 bmaj (Jy, no beam, no residual). The negative part within
  r ≤ 4 bmaj is reported per arm.
- **M3, the blank-position null:** the same M0 estimator at 400 blank positions,
  drawn uniformly within 0.95° of the phase centre (seed 6566). A position is
  rejected when any pixel within 4 bmaj has |image| > 5 times that arm's Q2
  robust rms in either arm, or when it is within 8 bmaj of an S23 source. Draws
  continue until 400 are accepted, or until 20,000 tries, after which the
  number found is used and reported. ΔF_blank = F_R − F_O\* at each position. The
  null distribution of a median of 23 is 10,000 bootstrap medians of 23 draws
  from ΔF_blank (seed 6566), and I_null is its central 95 % interval.
- **M4, the fit:** Theil-Sen on S23, ΔF = a + b · F_O\* (median of the pairwise
  slopes; a = median of ΔF − b F_O\*), with a 95 % bootstrap interval for b
  (2,000 resamples of the 23 sources, seed 6566).
- **M5, a source finder, if cheap:** PyBDSF (`bdsf` from public PyPI) on each
  arm's final MFS image, with the same settings for both (`thresh_isl 3`,
  `thresh_pix 5`, `rms_box (150, 50)`, `adaptive_rms_box False`, the
  restoring beam from the header). `Total_flux` of the PyBDSF source nearest
  each S23 position within 1 bmaj, and the median R / O\* over the S23
  sources found in both. If PyBDSF does not install or run within an hour of
  effort, M5 is "not checked".
- **M6, external catalogue (reported only, never decides):** the field (RA
  232.55°, Dec +29.02°) lies at RACS-low DR1's northern edge (Dec +30). If the
  owner says yes to the VizieR cone query during the task, as for DD4's fetch,
  the median F_X / S_RACS (scaled to the MFS reference frequency with α = −0.8)
  is reported per arm. This ratio cancels in R / O\*, so it cannot separate H1
  from H2. Without the owner's yes, M6 is "not checked" and goes to the
  coordinator.

## 5. Reproduction check (before the reading)

Each arm is compared with #65's numbers on its own (`final-vs-Ows.json`, and
`F-*.json` for Q1):

- **reproduced:** Q2 robust rms within 1 % of #65's (R 8.142e-5, O\* 7.882e-5
  Jy/beam), the peak within 1 %, and the per-source M0 flux against #65's with a
  robust scatter ≤ 56 µJy (a fifth of #65's R − O\* scatter);
- **exact:** additionally every per-source flux equal to 1e-6 relative (reported,
  not required).

If R is not reproduced, R is rerun once with #65's wheel (SHA-256
`2d9cd475…c863f`, still on nash) and that run is used, and both are reported. If
O\* is not reproduced, it is read as it is and the departure is reported, since
WSClean and QuartiCal threads need not repeat bit for bit. The M0 median of this
rerun is read in either case. A value outside 1.0376 ± 0.01 is reported as such.

## 6. Decision rule (frozen)

Read once, after both arms and the scoring have ended. All on S23.

1. **Not read:** an arm failed, K1 failed, or fewer than 200 blank positions were
   accepted. The reason is reported.
2. **H2-scale:** the bootstrap interval of b (M4) lies outside [−0.02, +0.02], or
   the M1 median ratio R / O\* is outside 1 ± 0.02. The flux scale differs. The
   component that carries it is named by M2: the model (t_C, and M1) or the
   restoring (t_C departs while M1 agrees).
3. **H2-additive:** not 2, and the median of ΔF on S23 lies outside I_null
   (M3). Extra flux is tied to the sources. M2 names the term (t_C, t_R or t_B)
   with the largest median Δ, and M1's negative part is reported.
4. **H1:** neither 2 nor 3. The flux scales match, M1 within 2 % and b within
   ±0.02. Q3's departure is the size that source-independent residual
   differences give this estimator, so it is not a flux difference. If M5 was
   run and its median is outside 1 ± 0.02, the outcome is reported as "H1, with
   M5 dissenting".
5. **"Flux matched"** for rang's selfcal against O\* on this cut, from this note's
   measures: outcome 4. Outcomes 2 and 3 mean "not matched", and section 7
   applies. This does not change #65's reading.

## 7. Stages and stop rules

1. Commit this note (frozen).
2. Commit `flux.py` with a plant test on synthetic images, before any cut image of
   this task is opened. The test uses Gaussian sources of known flux on a known
   beam, plus Gaussian noise (seed 6566), as "image = model ⊗ beam + residual".
   **K2:** M1 recovers the planted flux to 1e-6. K1 closes. A 5 % scale on
   one arm moves M1's median and b by 5 % ± 0.5 %. A constant +2 µJy/beam added
   to one arm's residual within the apertures only gives outcome 3, and the same
   offset added everywhere gives outcome 4.
3. Build the venv on nash, copy and check the base, then run R and O-ws (one
   16-slot hold each, normal priority). Score with #65's `score_all.sh` copy (Q1
   to Q3, the pair R, O-ws), then `flux.py`.
4. **Cross-imaging (diagnostic, pre-registered, run whatever the outcome):**
   GeMClean with R's final-image argv (read from R's run) on O-ws's CORRECTED_DATA,
   and WSClean with `oracle_arm.sh`'s image-3 argv on R's CORRECTED_DATA. M0, M1,
   M3 and M4 are computed for the four images in pairs: same imager with different
   calibration, and the same calibration with different imagers. Reported, not
   gated. The pairs say whether a difference follows the imager or the
   calibration.
5. Single read by section 6. A result section, with the receipts in
   `results/flux-gap-65/` and tool-timings rows (host nash).
6. **If H2:** find the cause in rang with the term M2 names and the cross-imaging
   pair. Candidates are the mask, negative components, restoring, MFS weighting and
   apply (the primary beam is not applied in either arm). A fix that changes results
   gets its own frozen note and is measured on this cut by this rule. It is
   implemented here only if it is small. `core/src/cal/delay_offset.rs` and
   `python/rang/cal_delay.py` are not edited, because another task owns them.
   **If H1:** no fix to rang. The proposal is a revised flux measure (M1 and the
   M3-normalised aperture) for the next comparison, which is an owner decision.

Stop rules: run root under 200 GB (two run copies of about 50 GB, a score MS of
about 25 GB, and the base copy of 21 GB); nash's user quota checked before each
stage (`quota -s`). If an arm fails twice, the note ships with what ran.

## Measured result (2026-12-07, nash; read once by section 6)

**Status: measured. Frozen outcome: H2-additive (term t_R), so "not matched"
(rule 5). The margin is small, and the cause is pointed at in amendment 1.**

**Runs** (nash, shared 16-slot holds, normal priority, nice 19 / ionice -c3, not
pinned; receipts in `results/flux-gap-65/runs/`; run root
`~/rang-data/outputs/20261207-flux-gap-65/`, everything kept):

| Step | Wall | Peak RSS | Note |
| --- | ---: | ---: | --- |
| venv build from `5f2f9eec` (`build.sh`, shared 8) | 396 s | 1.6 GB | `rang._core` from the branch (main `26f1d0fb` + note) |
| base copy + check (`verify_base.py`) | about 3 min | – | DATA/FLAG/WEIGHT_SPECTRUM files equal #65's manifest; every file equals #65's base |
| arm R, `rang-core selfcal` (`rang-cut.yaml`, 2 rounds) | 3,312 s | 44.0 GB | rc 0 |
| arm O-ws (WSClean 3.7 w-stacking + QuartiCal L1) | 2,624 s | 87.5 GB | images 566, 566, 568 s; solves 478, 445 s |
| #65 scoring (`score_all.sh`, Q1-Q3) | 1,534 s | 4.9 GB | C1 passes both arms (median rel. 2.2e-8) |
| cross-imaging Xg (GeMClean, R's argv, O-ws's MS) / Xw (WSClean, image-3 argv, R's MS) | 395 / 633 s | 14.1 / 3.0 GB | rc 0 |
| `flux.py` pairs (5) / PyBDSF (2 images, own venv) | 100 / 128 s | 1.7 GB / – | |

The walls are not timings of the comparison: the host was shared and the runs were not pinned.

**Reproduction (section 5):** R is **exact**: Q2, peak and all 23 M0 fluxes are
bit-equal to #65. So main with sd-parallel gives #65's R images. O-ws is
**reproduced, not exact**: Q2 +1.5e-5 relative, peak +1.3e-5, per-source
flux robust scatter 1.5 µJy (limit 56), largest single change 1.4 %. #65's
Q1-Q3 repeat: E_R / E_O\* = 1.004 (F 8.428e-5 / 8.396e-5, T 1.920e-5), Q2
1.033, **Q3 = M0 = 1.0375**, scatter 0.057.

**Measures, R against O\* (`runs/flux/main.json`):**

| Measure | Value |
| --- | --- |
| M0 median R / O\* | 1.0375 |
| M1 model flux, median R / O\* | **0.998** |
| M4 Theil-Sen b (95 % bootstrap) | 0.0052 (−0.010, +0.034); a = +108 µJy |
| M3 median ΔF on S23 against I_null (400 blanks, 1,049 tries) | **+123 µJy against [−114, +105] µJy** (blank ΔF robust sd 223 µJy) |
| M2 median Δ per term | t_R +114 µJy, t_B +48 µJy, t_C −16 µJy |
| K1 | 2.1e-16 |
| M5 PyBDSF total flux, median R / O\* (23 of 23 matched) | **1.001** (0.949-1.107) |
| M6 | not checked (no owner yes for the VizieR query) |

**Reading by section 6:** neither b's interval nor M1 lies outside 2 %, so this is not H2-scale. The
on-source median ΔF lies outside I_null, by 18 µJy, so rule 3 gives **H2-additive**. M2 names
**t_R**, the residual inside the aperture. Rule 5: **not matched** on this
note's measures. The model flux (M1) and PyBDSF's total flux (M5) agree within 0.2 %.

**Cross-imaging (stage 4, reported, not gated; `runs/flux/*.json`):**

| Pair | What differs | M0 | M1 | median ΔF / I_null (µJy) | flux.py outcome |
| --- | --- | ---: | ---: | --- | --- |
| R vs Xw | imager (GeMClean / WSClean), R's calibration | 1.023 | 1.000 | +98 / [−98, +107] | H1 |
| Xg vs O\* | imager, O\*'s calibration | 1.022 | 0.998 | +92 / [−97, +97] | H1 |
| R vs Xg | calibration (rang / QuartiCal), GeMClean | 1.004 | 1.001 | **+21 / [−21, +17]** | H2-additive (t_R) |
| Xw vs O\* | calibration, WSClean | 1.004 | 1.002 | **+36 / [−22, +17]** | H2-additive (t_R) |

The two parts separate. The imager accounts for about 2.2 of Q3's 3.8 %. That part is
as large as the blank-position scatter allows (blank sd about 215 µJy), and both imager
pairs read H1. The calibration accounts for about 0.4 %, a small excess of residual
flux at the sources (+21 to +36 µJy) that blank positions do not show (their sd is about 38 µJy).
It appears with either imager.

## Amendment 1 (2026-12-07, after the read; post hoc, a diagnostic only)

Seen after the read: QuartiCal's `mad_flags` (`output.flags true`, #65 section
3.3) flagged 0.19 % more of the A cells in O-ws's run MS (24.37 % to 24.56 %).
rang's selfcal flagged none (R's run MS equals the base, 24.37 %). CARACal's
shipped settings carry CubiCal's madmax (`flag_madmax: true`, `madmax_flag_thr
[0, 10]`). #65 gave arm O the QuartiCal equivalent, but rang's selfcal has no such
pass: `calibrate.solver_flags` exists for G and B only (issue #58). So #65's arm R
**lacks one of CARACal's settings**. This is a translation gap in #65 section 3.2.

**Diagnostic Rf (registered before it runs):** a copy of R's run MS with O-ws's
FLAG OR-ed in (R's CORRECTED_DATA unchanged), imaged by GeMClean with R's
final-image argv. Pairs Rf vs Xg (calibration without the flag difference) and
Rf vs R. Reading, reported only: if Rf vs Xg reads H1 with |median ΔF| inside
I_null, the flag difference accounts for the calibration part. If not, the gains
themselves do. This cannot change the frozen outcome above.

### Amendment 1 result (diagnostic, post hoc, reported only)

Rf took 362 s (GeMClean, 14.1 GB) and added 1,742,420 flagged cells (O-ws's mad flags,
over all channels and correlations); `runs/flux/Rf-*.json`, `runs/cross/Rf/`.

| Pair | M0 | M1 | median ΔF / I_null (µJy) | rms (R-role / O-role, µJy/beam) | flux.py outcome |
| --- | ---: | ---: | --- | --- | --- |
| Rf vs Xg (R's gains + O's flags against O's gains + O's flags; both GeMClean) | **1.0000003** | 0.99995 | **+0.01 / [−2.6, +2.1]** | 79.92 / 79.91 | H1 |
| Rf vs R (flags only) | 0.995 | 0.999 | −21 / [−15, +23] | 79.92 / 81.42 | H2-additive (t_R) |
| Rf vs O\* (post hoc: rang with QuartiCal's flags against O\*) | 1.027 | 0.998 | +112 / [−97, +101] | 79.92 / 78.82 | H2-additive (t_B) |

`score.py final` on Rf against O-ws (#65's Q2 and Q3, post hoc): Q2 1.014,
**Q3 1.0269**, scatter 0.049.

**What this shows.** Once the flags are the same, rang's round-2 Sd gains and
QuartiCal's give images equal to within µJy (Rf vs Xg). **The calibration part of the
gap (+21 to +36 µJy per source, about 0.4 % in M0, and 1.9 % of R's
residual rms) is the 0.19 % of cells that QuartiCal's mad-flagging
removed.** rang's selfcal has no such pass, so it is a missing CARACal setting
in arm R, not a gain error. The fix is proposed in
[selfcal-madflags.md](selfcal-madflags.md).

**What remains is the imager** (GeMClean against WSClean on the same data: Xg vs
O\*, R vs Xw, Rf vs O\*). M0 is 1.022-1.027. M1 (0.998-1.000) and PyBDSF (1.001) agree.
The on-source median ΔF is +92 to +112 µJy against nulls of about ±100 µJy. That is
on the rule's edge: Xg and Rf are equal to within a few µJy per source, yet read H1
and H2-additive. A median of 23 values with per-source scatter of about 280 µJy
moves by about 20 µJy when the values move by a few µJy. The term that is consistent
across all three imager pairs is t_B, the annulus level: the median Δt_B is +83 to
+103 µJy, so GeMClean's 3-4 beam annulus around the sources sits lower. t_R
is not consistent: +2 µJy for R vs Xw, +52 to +55 µJy for the pairs with O\*'s
flags. **Clean depth does not explain it:** on O-ws's MS, GeMClean (Xg) stopped at
39.2 µJy against WSClean's 38.7 µJy. GeMClean used 4 major cycles against 5, and
25,648 iterations against 26,557. The whole-image MFS model sum is 4.1145 against
4.1206 Jy (0.15 %), and the negative model is −65 against −50 mJy over the whole
image. **Negative CLEAN components near the sources are not the cause:** within
4 beams of the 23 sources both imagers hold the same two negative components
(−1.4 mJy), in every pair. Open, and hypotheses only: padding (WSClean
`-padding 1.3`, GeMClean none), the gridder (w-stacking against GeMClean's exact
gridder), the last major cycle, and the restoring of the MFS residual. This is follow-up 2
below.

## Conclusion and follow-ups

- By the frozen rule the outcome is **H2-additive (t_R): not matched**. #65's
  LOSS stands.
- The flux scales agree: M1 0.998, PyBDSF 1.001, Theil-Sen b 0.005. Q3's 3.8 % is
  additive (+108 µJy) and comes from two sources. One is calibration, about 0.4 %,
  traced to the missing madmax flags. The other is the imager, about 2.2-2.7 %, at
  the edge of the blank-position null, visible as a lower annulus level
  around sources in GeMClean's images; its cause is open.
- **Follow-up 1 (proposed, frozen note [selfcal-madflags.md](selfcal-madflags.md)):**
  CARACal's madmax as a selfcal flag pass after each Sd solve. It is not implemented
  here, because the pass belongs in the Sd solve path
  (`python/rang/cal_delay.py`), which another task owns now.
- **Follow-up 2 (owner decision, not proposed here):** GeMClean against WSClean on
  one calibrated MS (O-ws's) with and without WSClean's padding, and with WSClean's
  gridder (`-use-wgridder`) against w-stacking. This would locate the lower
  annulus level in GeMClean's images. Until then, a
  matched selfcal comparison on this cut cannot pass #65's Q3 (2 %) even with
  follow-up 1. The rerun of Rf against O\* gives Q3 1.027.
- **Measure:** this note's M1 and PyBDSF agree with each other and with the
  peaks. #65's aperture Q3 on sources of a few mJy carries about ±100 µJy of
  imager-dependent residual per source. For the next comparison the owner could adopt M1
  or PyBDSF as the flux measure.

**Receipts note.** `runs/flux/bdsf-R.json` and `bdsf-O.json` were written before
`flux.py` normalised PyBDSF's RA (reported in (−180, 180]); `bdsf-ratio` wraps
RA differences, so `bdsf-ratio.json` is right as stored. Xw's WSClean run wrote
MODEL_DATA into R's run MS after scoring, and nothing read it afterwards. The PyBDSF
venv (numpy 2.2.6) is built by `build.sh`, and `post.sh` uses it.
Kept on nash for the follow-ups (60 GB, `~/rang-data/outputs/20261207-flux-gap-65/`):
O-ws's run MS (48 GB, round-2 flags and CORRECTED_DATA), every final image,
model and residual (R, O-ws, Xg, Xw, Rf), R's selfcal directory (gain stores,
round images), and the score directory without its MS. Removed after the read:
the base copy (#65's base stays), R's run MS, the score MS, Rf's MS and the
build venvs.

## Follow-up 2 (2026-12-09, post hoc, diagnostic; not a science claim)

Branch `flux-gap-2` from main `b51bec72`. Engineering diagnostic: no frozen
note, every number below was seen as it came. It does not change the frozen
outcome above or #65's LOSS. Question: why GeMClean's images of one calibrated
MS (O-ws's round-2 CORRECTED_DATA) differ from WSClean's by +92 µJy median per
source (Xg vs O\*), seen as a lower 3-4 beam annulus.

**Runs** (nash, run root `~/rang-data/outputs/20261209-flux-gap-2/`, shared
holds, nice 19 / ionice -c3; O-ws's run MS copied to `ows.ms` and the
flux-gap-65 images to `ref/`; receipts in `results/flux-gap-2/runs/`, scripts
`results/flux-gap-2/`). WSClean is 3.7 in #65's KERN SIF (`rang-o-casa_6.7.6.14.sif`)
with `oracle_arm.sh`'s image-3 argv, plus `-no-update-model-required` and a
per-arm `-temp-dir`. GeMClean is Xg's argv from a venv built from `ac67460c`
(this branch). Measures: flux-gap-65's `flux.py pair` (M0, M1, M3 null, M2
terms; first prefix plays R), `diag.py` (annulus medians, with a null at the same 400 blank
positions, bootstrap medians of 23, seed 6566), `imdiff.py` (pixel
differences within 0.95°).

**Finding 1: O\* never used w-stacking.** WSClean 3.7's default gridder is
`wgridder` (`wsclean --help`: "Default: wgridder"). `-nwlayers-factor 3` acts only with
`-gridder wstacking`, so #65's O-ws (and this note's O\*, Xw, Rf vs O\*) used
ducc's wgridder at WSClean's default accuracy 1e-4, the same gridder and accuracy as GeMClean.
Dirty images with `-use-wgridder -wgridder-accuracy 1e-4` and with O\*'s flags
agree to 1.5e-7 of the peak. #65 section 3 ("w-stacking as shipped") is
therefore wrong for WSClean 3.7: CARACal with `use_wgridder: false` passes no
gridder flag and gets wgridder.

**Finding 2: the weight grid.** WSClean sizes its imaging-weight grid from the
padded image, so `-padding` sets the uv cell of Briggs weighting. GeMClean has
no image padding (its gridder is exact over the field) and its weight grid was fixed at
WSClean's default padding 1.2 (`input.rs`, `stokes.rs`). #65 translated
everything except `-padding 1.3` (#65 section 3.2: "not translated"). Same
visibility count and visibility-weight sum in every channel, but the
imaging-weight sums (WSCIMGWG) differ by 0.58 %, 0.63 % and 1.18 % (channels
0-2, `runs/flux/imgwg.txt`).

| Arm pair (same MS) | What differs | Pixel difference, MFS dirty (max / peak; rms) | M0 | median ΔF / I_null (µJy) | blank ΔF sd (µJy) | rms A / B (µJy/beam) | annulus Δ S23 / null (µJy/beam) |
| --- | --- | --- | ---: | --- | ---: | --- | --- |
| Xg vs O\* (flux-gap-65) | imager and padding 1.2 / 1.3 | 1.26e-3; 44.4 µJy/beam | 1.0221 | +92 / [−97, +97] | 211 | 79.91 / 78.82 | −6.1 / [−7.5, +6.9] |
| WSClean 1.2 vs WSClean 1.3 (c-o12 vs c-o13) | padding only | (dirty 1.2 vs Xg: 9.3e-6) | 1.0168 | +78 / [−100, +105] | 211 | 79.90 / 78.82 | −6.0 / [−7.6, +7.1] |
| Xg vs WSClean 1.2 (c-o12) | imager only | 9.3e-6; 0.10 µJy/beam | 0.9999 | −0.4 / [−3.2, +2.8] | 6.3 | 79.91 / 79.90 | – |
| **GeMClean `-padding 1.3` (g13) vs O\*** | imager only | **8.3e-6; 0.09 µJy/beam** (PSF 3.6e-6) | **1.0003** | **+4.0 / [−3.4, +2.8]** | **7.2** | **78.81 / 78.82** | **+0.10 / [−0.20, +0.11]** |
| WSClean 1.3 rerun (c-o13) vs O\* | reproduction | 1.1e-6 | 1.0000 | −0.1 / [−0.4, +0.4] | 0.7 | 78.82 / 78.82 | – |
| WSClean `-gridder wstacking` 1.3 (c-ws13) vs O\* | gridder only | 1.34e-3; 6.0 µJy/beam | 0.995 | −15 / [−39, +43] | 80 | 79.51 / 78.82 | +0.7 / [−2.3, +1.4] |
| GeMClean default (g12) vs Xg | build control | 20 FITS byte-identical | – | – | – | – | – |

(`runs/flux/*.json`, `runs/flux/annnull.jsonl`, `runs/flux/imdiff.jsonl`. The
dirty column compares the MFS dirty images of the two arms, or of the named
`-niter 0` arm where the CLEAN arm made none.)

**Reading.**

- The whole imager part of Q3 follows the padding. WSClean against itself at 1.2 and 1.3
  reproduces it: M0 1.017, t_B +102 µJy, t_R +51 µJy, and the annulus −6.0 µJy/beam,
  against Xg vs O\*'s 1.022, +103, +52 and −6.1. GeMClean with WSClean's padding
  agrees with WSClean on dirty image, PSF and weight sums to a few 1e-6 of the
  peak, and on the CLEAN images: M0 1.0003, the same rms, blank ΔF sd 7 µJy instead of 211.
- **It cannot be told apart from blank positions.** The "lower annulus" (−6.1
  µJy/beam on S23) lies inside the null of the same annulus at blank positions
  ([−7.5, +6.9]), and WSClean against itself (1.2 vs 1.3) gives the same −6.0. A
  different weighting gives a different noise image (rms 79.9 against 78.8 µJy/beam),
  and an aperture-minus-annulus flux of a few-mJy source samples it: the
  blank ΔF sd is 211 µJy. The +92 µJy median over 23 sources was at the edge of that null
  in flux-gap-65 for this reason. Restoring is excluded directly: the restored-model
  term is 0.00 µJy/beam at the annulus.
- M0 as a median of ratios is jumpy at this level: Xg and c-o12 agree per source
  to about 6 µJy, yet give 1.0221 and 1.0166 against O\*.
- With matched padding the residual GeMClean − WSClean difference is +4 µJy median per
  source (0.03 % in M0), outside its very narrow null (±3 µJy): flux.py labels it
  H2-additive (t_R). Its size is that of deconvolution differences (GeMClean 4 major
  cycles and 26,601 components, WSClean 5). It is not followed up.
- w-stacking against wgridder at padding 1.3: −15 µJy, inside its null, and rms
  +0.9 %. This arm is reported for the question asked; no #65 arm used w-stacking.

**Mechanism.** WSClean's `-padding` enlarges its weight grid, so its Briggs uv cell
is 1/(1.3 × field) instead of 1/(1.2 × field). The evidence is GeMClean with the weight grid at 1.3,
whose imaging-weight sums equal WSClean's to 1e-12 in every channel (they were 0.6-1.2 %
apart), not WSClean's source, which was not read here. GeMClean, without a padding option, kept 1.2. The images differ by a weighting, which is a different PSF (main lobe within
1.5 beams 0.24 % smaller, wings at 3-32 beams higher in GeMClean's) and a
different noise realisation. Neither the gridder, nor GeMClean's deconvolution, nor its restoring
contributes at the measured level. The fitted restoring beam follows the weighting
too: g13 against O\* 29.65509″ × 11.39693″ at 20.22998° against 29.65507″ × 11.39693″ at 20.22998°
(Xg 29.6374″ × 11.3821″, equal to WSClean at 1.2).

**Change on this branch (small, default unchanged).** `gemclean -padding <f>`
(WSClean's flag) sizes the weight grid: `padded_size(size, f)` in
`input::gridding_weights_tapered` and `stokes::ImagingGrid` (default 1.2). There is no image
padding, because the gridder needs none. The default path's outputs are byte-identical
(g12 against Xg, 20 FITS files by `cmp`). Only the joined, no-mf Stokes I path was run with
`-padding 1.3`; the other call sites (per-channel and mf weighting, the polarisation
paths) are compiled and pass the unit tests but were not run on data. The change comes with new unit tests (`padding_sets_the_uv_cell_of_the_weight_grid`,
`padding_sets_the_weight_grid_only`) and `docs/cli.md`.

**Proposed next (not built).**

1. Nothing more is needed to express it in a pipeline config: `image.extra_args`
   passes through to gemclean, so a CARACal-matched arm R carries
   `extra_args: [-no-mf-weighting, -padding, "1.3"]`. A first-class key `image.padding` is
   optional.
2. A matched repeat of #65 (R with madmax flags, follow-up 1, and padding 1.3) is
   expected to close Q3 to the calibration-free level (Rf vs Xg gave 1.0000003). That
   is a measurement for a frozen note, not this diagnostic.
3. #65 section 3's "w-stacking as shipped" should read "wgridder (WSClean 3.7's
   default; `-nwlayers-factor` has no effect)". That is a dated correction for the coordinator.

**Run root.** `~/rang-data/outputs/20261209-flux-gap-2/` holds 61 GB: `ows.ms` (48 GB, a copy) and
the arm images. It can be discarded once this is merged. flux-gap-65's run root
(60 GB) is still kept for #65 follow-ups. The nash worktree
`~/Worktrees/rang/flux-gap-2` and the venv `~/Build/tmp/20261209-flux-gap-2` are
removed with the branch.
