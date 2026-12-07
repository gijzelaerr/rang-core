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

**Status: proposed. Nothing rerun.**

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
