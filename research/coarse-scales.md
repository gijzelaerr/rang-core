# Rang: large multiscale scales on coarse grids (N7)

Status, 2026-12-07: **null, N7 closed.** The lattice flag exists (`-multiscale-lattice
<13|6>`, a research flag) and both rules pass rule 1 on the simulated sky (section 3b), but both
fail rule 2 on ESO 137-006 (section 3c): arm minus control 4.7σ and 5.3σ rms on source against
1.55σ allowed, 205σ and 216σ at most against 52σ. Section 4 is not built. Follows
[speed-research-2.md](speed-research-2.md) N7 and its stage 0 (section 4a). No novelty claim:
multi-resolution CLEAN is Wakker and Schwarz (1988); the question is only whether GeMClean's
sub-minor loops can use it without changing the image more than rounding does.

Status, 2026-12-07 (later): the flag `-multiscale-lattice` was removed from gemclean in commit 12d2c502
(branch `dead-flags`); the measurements below were made with it, before that commit.

## 1. What is proposed

A sub-minor loop at scale `s` works on maps that are low-pass: the residual convolved with the
shape, and the twice-convolved PSF. For `s >= 4 d` these are sampled on a grid decimated by `d`
(a power of two), and the loop runs there:

| step of the loop | today | proposed |
| --- | --- | --- |
| convolved residual maps (per channel) | inverse transform at `n` | inverse transform at `n / d` |
| scale search (`find maxima`) | maps at `n` for every scale | maps at `n / d_s` |
| peak and subtraction (`components`) | `n²` pixels per pass | `(n / d)²` |
| twice-convolved PSF build and store | `(2n)²`, 1.1 GB at 4800² | `(2n / d)²` |
| components into the model, resync of the residual | full grid | **full grid, unchanged** |

Component centres of that scale lie on the lattice of multiples of `d` pixels. The model, the
resync and the major cycles stay on the full grid in f64, so the residual is always consistent
with the model: decimation changes which components are picked, never the bookkeeping. That is
the same class of change as the rounding-level control of 4c, which is why the yardstick applies.

Sampling at lattice points is exact for the values at those points (N2's 1.2-3.3 % error was the
interpolation back to the full grid, which this design does not do). What is lost: a peak between
lattice points is seen up to `d / 2` pixels off, and a shape cannot be centred off the lattice.

## 2. Ceiling, from stage 0 (measured in 4a, f64, traced run of 2,354 s)

Scales >= 52 px: 254 of 803 loops. Of their timers, find maxima 127 s, map convolution 96 s,
components 214 s and twice-convolved builds 172 s go down by about `1 / d²`; resync 176 s stays.
About 610 s, **26 % of that run** [estimate from measured timers]. With `d = 2` at 13 and 26 px
(the `s / 6` arm only) another 338 s falls to a quarter. Under the f32 default the transforms are 1.8-2.4 times cheaper
and the split must be re-measured before any figure is claimed. Memory: the twice-convolved PSFs of
scales >= 52 px shrink from 1.1 GB to at most 70 MB each [estimate], so all are held and none
rebuilt.

## 3. Stage 0: the quality question first, at no speed (hours)

The image effect of the lattice can be measured without the coarse-grid arithmetic: restrict the
component centres of scale `s` to multiples of `d_s` on the full grid. That is new code, small: a
per-scale lattice mask intersected with whatever mask is in force (the FITS mask, the eroded masks
of `-fits-mask-scales` in [mask-scales.md](mask-scales.md), or the automatic per-scale masks,
which otherwise replace the others after the switch), behind a research flag. Everything else is
today's path. If the image holds, the coarse-grid arithmetic is worth writing; if not, N7 is closed
as a null at the cost of a day.

- Arms: `d_s = 1` (control), `d_s = largest power of two <= s / 13` (1, 2, 4, 4, 8, 16, 32 for
  scales 13 to 827 px at ESO 137-006's settings), and `<= s / 6` (2, 4, 8, 16, 32, 64, 128).
- Fields: the simulated sky with truth of [gemclean-ms-mask.md](gemclean-ms-mask.md) (extended
  Gaussians, known fluxes), then ESO 137-006 at 4800² x 6 with 4c's settings, all arms from one
  binary in the same hour, precision given explicitly.

**Rule (frozen with this note).** For an arm to pass:

1. Simulated sky: summed model flux within 0.5 % of the control's, and the rms of
   (restored − truth convolved with the beam) at most 1.05 times the control's.
2. ESO 137-006: ring rms and peak / rms within 2 % of the control's; deepest negative not deeper
   by more than 1σ; rms of (arm − control) off and on source and the maximum difference each at
   most 1.5 times the yardstick's (0.109σ, 1.03σ, 34.8σ; 4c).
3. Components and sub-minor loops are reported per scale; a rise of more than 20 % in loops at
   any scale is reported as a cost against the ceiling of section 2.

`s / 13` passes and `s / 6` fails: build with `s / 13`. Both fail: null, recorded here, N7 closed.

## 3a. Stage 0 on the simulated sky: settings, fixed 2026-12-07 before the first run

Dated additions to section 3; the rule is as frozen. Committed before the flag's code and before
any arm ran.

- **The flag.** `-multiscale-lattice <13|6>`: a component of scale `s` is centred only on pixels
  whose x and y, relative to the centre pixel `n / 2`, are multiples of `d_s`.
- **Reading of `d_s`.** The largest power of two `<= round(s) / rule`, `s` rounded to whole pixels
  as the log prints it, at least 1. Only this reading gives section 3's lists: ESO 137-006's
  scales are 12.92, 25.85, 51.70, 103.39, 206.78, 413.56, 827.13 px, and 25.85 / 13 < 2.
- **Field and settings.** H4 (`20261103-gemclean-heldout/sim/data/h4.ms`, 30 points, 31 Gaussians
  of FWHM 28-156″, 7.817 Jy) with the settings of G5's H4 run
  ([g5-multiscale.md](g5-multiscale.md), section 3): `-size 2048 2048 -scale 1.5asec -weight
  briggs 0.5 -niter 1000000 -gain 0.1 -mgain 0.8 -nmiter 1000 -abs-threshold 0.0001 -multiscale`,
  no mask, `-j 8`, shared slots on glacier. Not the S arms of [mask-scales.md](mask-scales.md):
  their control (S0, a mask of discs on the points) diverges, and S1 uses scale 0 only, where the
  lattice is no restriction. H4's scales are 0, 14, 29, 58, 115, 230, 461, 922 px: `d_s` is 1, 1,
  2, 4, 8, 16, 32, 64 with rule 13 and 1, 2, 4, 8, 16, 32, 64, 128 with rule 6.
- **Gated set (P).** Control, rule 13, rule 6 with the command line's default precision (the f32
  minor loop), one binary built from a committed tree, back to back.
- **Reported sets, judged by the same rule against their own control, not gated.** D: the same
  with `-multiscale-double` (f64). A: f32 with `-auto-mask 6 -auto-threshold 1` and no
  `-abs-threshold` (G4's A2), for the automatic per-scale masks.
- **Rule 1's quantities.** Model flux: the sum of the model image. The rms is over the whole
  image, of the restored image less the truth convolved with the control's fitted restoring beam
  (analytic: points and circular Gaussians at their true sub-pixel positions). Reported beside
  it: the same rms over the central 2N/3, inside discs of 2 FWHM on the Gaussians and outside
  them; the residual's rms; the largest difference.
- **A control that tests nothing is reported as such, not as a pass:** the control must end
  `Normal` and carry components at scales whose `d_s` is above 1.
- **Automatic masks.** While tracking, a scale's mask records the pixels where it placed
  components, as today; with the flag those are lattice pixels, so after the switch the scale
  cleans inside lattice pixels only.
- Scripts: `research/results/coarse-scales/`.

## 3b. Stage 0, simulated sky, measured (2026-12-07)

glacier, 8 shared slots, twelve runs back to back in 7 minutes (03:23-03:30). Binary of
`d3cddfa8` (branch `coarse-scales`; later commits change a test-only line, the docs and this
note); the base binary is `origin/main` `2bdf6177`. Settings as 3a.
Results, scripts, logs and binary hashes: `research/results/coarse-scales/`. σ below is the
control's residual rms, 24.5 µJy (set A: 23.9).

**Rule 1: both rules pass in every set.** Model flux within 0.14 % of the control's (allowed
0.5 %); rms of (restored − truth ⊛ beam) 0.9990 to 0.9999 times the control's (allowed 1.05).

| arm | model, Jy (vs control) | rms, µJy (ratio) | ratio in / outside apertures | max abs, µJy | components | loops | majors | clean / wall, s | rule 1 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| P-c (f32, gated set) | 7.8133 | 23.884 | – | 209 | 21,115 | 232 | 5 | 15.0 / 24.0 | control |
| P-13 | 7.8145 (+0.015 %) | 23.874 (0.9996) | 0.9946 / 1.0003 | 210 | 21,201 | 239 | 5 | 14.8 / 23.7 | **pass** |
| P-6 | 7.8062 (−0.091 %) | 23.860 (0.9990) | 0.9935 / 0.9998 | 209 | 20,733 | 235 | 5 | 14.5 / 23.5 | **pass** |
| D-c (f64) | 7.8144 | 23.880 | – | 208 | 21,135 | 217 | 5 | 18.2 / 27.2 | control |
| D-13 | 7.8144 (−0.001 %) | 23.864 (0.9993) | 0.9922 / 1.0004 | 209 | 21,033 | 240 | 5 | 19.4 / 28.4 | **pass** |
| D-6 | 7.8061 (−0.107 %) | 23.861 (0.9992) | 0.9943 / 0.9999 | 207 | 20,886 | 232 | 5 | 20.1 / 29.7 | **pass** |
| A-c (f32, automatic masks) | 7.8174 | 23.715 | – | 153 | 48,264 | 682 | 6 | 38.8 / 48.2 | control |
| A-13 | 7.8090 (−0.106 %) | 23.708 (0.9997) | 1.0000 / 0.9997 | 149 | 49,600 | 792 | 7 | 41.8 / 50.9 | **pass** |
| A-6 | 7.8068 (−0.135 %) | 23.714 (0.9999) | 1.0013 / 0.9997 | 156 | 48,805 | 714 | 7 | 38.1 / 47.4 | **pass** |

Truth 7.8169 Jy. Every run ends `Normal` with stop `Threshold`. The controls are real controls: 7,721
(P), 7,578 (D) and 11,933 (A) of their components are at scales that rule 13 restricts (29 px and
above), and 6.09 to 6.10 Jy of the model. The restoring beam is the same in all nine runs
(14.05″ × 8.31″). Wall times are shared-slot, single runs: no timing claim; the flag is not
meant to be faster.

**Components / sub-minor loops per scale** (rule 3).

| arm | 0 px | 14 px | 29 px | 58 px | 115 px | 230 px | 461 px | 922 px |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `d_s`, rule 13 | 1 | 1 | 2 | 4 | 8 | 16 | 32 | 64 |
| `d_s`, rule 6 | 1 | 2 | 4 | 8 | 16 | 32 | 64 | 128 |
| P-c | 12,556 / 99 | 838 / 7 | 4,002 / 33 | 3,056 / 41 | 388 / 23 | 234 / 23 | 41 / 6 | 0 / 0 |
| P-13 | 12,544 / 110 | 806 / 5 | 3,850 / 31 | 3,232 / 39 | 477 / 24 | 266 / 26 | 26 / 4 | 0 / 0 |
| P-6 | 12,455 / 105 | 807 / 8 | 3,495 / 32 | 3,137 / 39 | 562 / 23 | 262 / 25 | 15 / 3 | 0 / 0 |
| D-c | 12,556 / 85 | 1,001 / 7 | 3,815 / 31 | 3,095 / 41 | 374 / 23 | 252 / 24 | 42 / 6 | 0 / 0 |
| D-13 | 12,603 / 109 | 948 / 6 | 3,494 / 31 | 3,277 / 39 | 414 / 24 | 265 / 26 | 32 / 5 | 0 / 0 |
| D-6 | 12,465 / 102 | 635 / 8 | 3,881 / 32 | 3,067 / 39 | 563 / 23 | 260 / 25 | 15 / 3 | 0 / 0 |
| A-c | 33,388 / 313 | 2,943 / 52 | 7,068 / 107 | 3,844 / 99 | 577 / 53 | 403 / 49 | 41 / 9 | 0 / 0 |
| A-13 | 34,868 / 385 | 2,563 / 56 | 6,398 / 105 | 4,566 / 109 | 845 / 76 | 329 / 53 | 31 / 8 | 0 / 0 |
| A-6 | 33,582 / 335 | 2,834 / 53 | 7,003 / 101 | 4,102 / 112 | 965 / 74 | 319 / 39 | 0 / 0 | 0 / 0 |

Rises above 20 % in loops at a scale, the cost rule 3 asks for: none in the gated set P (largest:
P-6 14 px +14 %, 7 to 8; P-13 230 px +13 %, scale 0 +11 %); D-13 scale 0 +28 % (85 to 109), and
D-6 scale 0 at the limit (+20 %, 85 to 102); A-13 scale 0 +23 % (313 to 385) and 115 px +43 %
(53 to 76), with one more major cycle and +16 % loops in all (682 to 792); A-6 115 px +40 % (53
to 74), one more major cycle, +5 % in all. With the automatic masks the 115 px
scale places 1.5 to 1.7 times the components. The 922 px scale is used by no run, and A-6 does
not use 461 px (41 components in A-c).

**The run without the flag is the same bytes.** The three controls against the same commands with
the `origin/main` binary: all five FITS files (dirty, image, model, PSF, residual) have the same
SHA-256 in each of P, D and A (`identity.txt`; f32, f64, automatic masks). In the unit test a rule
that leaves every step at 1 gives the model, the residual and the picks of the run without the
flag bit for bit (20 cases).

**What the test could see.** The rms is the noise: 23.9 µJy against a residual rms of 24.5. A
5 % rise needs an added error of 7.6 µJy rms over the whole image (0.31σ). The gate is coarse on
this field; the aperture ratios (0.992 to 1.001 on the 2 FWHM discs of the Gaussians, 10.7 % of
the image's pixels) say the same and are not gated.

*Post hoc, 2026-12-07 (`differences.py`; not part of the rule).* The restored image of each arm
less its control, in the control's σ: rms and largest, over the whole image, off source and on
source (discs of 2 FWHM on the Gaussians and 6 px on the points, 10.8 % of the pixels).

| | all: rms | largest | off source: rms | largest | on source: rms | largest |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| P-13 − P-c | 0.068 | 2.84 | 0.039 | 0.81 | 0.174 | 2.84 |
| P-6 − P-c | 0.102 | 2.80 | 0.052 | 0.93 | 0.272 | 2.80 |
| D-13 − D-c | 0.069 | 2.25 | 0.040 | 0.82 | 0.177 | 2.25 |
| D-6 − D-c | 0.102 | 2.85 | 0.052 | 0.94 | 0.272 | 2.85 |
| A-13 − A-c | 0.130 | 4.30 | 0.066 | 2.24 | 0.349 | 4.30 |
| A-6 − A-c | 0.160 | 4.70 | 0.081 | 3.33 | 0.429 | 4.70 |
| D-c − P-c (f64 against f32, no lattice) | 0.015 | 0.44 | 0.009 | 0.33 | 0.037 | 0.44 |

On this field the lattice changes the image 4.5 to 7 times as much as the precision of the minor
loop does in sets P and D, and 9 to 11 times with the automatic masks (set A against the same
f32/f64 pair; A has no f64 control). It is still a tenth of the noise over the image, and neither
arm is nearer the truth than its control by more than 0.1 %. H4 has no f64 rounding pair, so this
is not section 3's yardstick (that is rule 2's, on ESO 137-006). Indicative only, a different
field and dynamic range: rule 2 allows 0.16σ off source, 1.55σ on source and 52σ at most; H4's
arms are at 0.04 to 0.08σ, 0.17 to 0.43σ and 2.3 to 4.7σ.

**Outcome.** Rule 1 is met by both rules in the gated set and in both reported sets. The stage 0
decision (build with `s / 13`, or close N7) needs rule 2: the ESO 137-006 arms at 4800² × 6 have
not run.

**What the flag does** (`core/src/gemclean/multiscale.rs`). `Run::lattice` holds `d_s` per scale.
`Run::scale_peak` is the one place a scale's peak is searched (`find_maxima`, its serial
reference, the trace's `exact`): inside the border, the mask in force (`mask_of`: none, the FITS
mask, the eroded masks of `-fits-mask-scales`, or the automatic mask after the switch) and the
lattice. The sub-minor loop's position scan steps over the same lattice under the same mask, so
the loop's components come from lattice pixels only. The automatic mask's tracking is unchanged:
it marks the pixels where a scale placed components, which are lattice pixels, so no other pixel
of a restricted scale enters its mask. Both precisions and both resyncs share this code. The
report gains `lattice_rule` and per scale `lattice_step` with the flag only. Unit tests:
`lattice_steps_are_the_notes`, `a_lattice_confines_each_scales_centres` (image side 100, so the
lattice is not through pixel 0; f64 and f32, both resyncs, no mask, FITS mask, bounding mask,
automatic mask with and without a FITS mask; every component on its scale's lattice, the picks
differ from the run without the flag).

## 3c. Stage 0, ESO 137-006, measured (2026-12-07): both rules fail rule 2, N7 closed

nash, 8 shared slots per arm under the lock, binary of `origin/main` `26f1d0fb`, 4800² × 6
channels joined, 9 scales, `-auto-mask 4 -auto-threshold 1 -memory-limit 31`, 8 threads, f32
multiscale (the default; the reports say `single: true`). Each arm ends `Normal`, stop
`Threshold`, 7 major cycles. Scripts, reports, logs and scores:
`research/results/coarse-scales/eso137/`. σ is 1.4826 MAD of the control's residual in the ring
of 12 to 25′, 19.79 µJy/beam.

| | control | `s / 13` | `s / 6` | allowed |
| --- | ---: | ---: | ---: | --- |
| ring rms, µJy/beam (ratio) | 19.839 | 19.967 (1.0064) | 19.928 (1.0045) | within 2 % |
| peak / rms (ratio) | 12,183 | 12,087 (0.9921) | 12,051 (0.9892) | within 2 % |
| deepest negative, µJy/beam (deeper by) | −745.0 | −839.3 (**4.76σ**) | −734.7 (−0.52σ) | 1σ |
| arm − control, rms off source | – | **0.177σ** | **0.200σ** | 0.164σ |
| the same on source | – | **4.69σ** | **5.28σ** | 1.55σ |
| largest difference | – | **205σ** | **216σ** | 52σ |
| rule 2 | | **fail** | **fail** | |
| peak, mJy/beam | 241.71 | 241.34 (−0.16 %) | 240.16 (−0.64 %) | – |
| model flux, Jy | 66.344 | 66.333 (−0.016 %) | 66.190 (−0.232 %) | – |
| components / sub-minor loops | 469,638 / 809 | 431,233 / 878 | 476,318 / 794 | – |
| wall, s (`/usr/bin/time`) / peak RSS, GiB | 2,098 / 21.6 | 2,064 / 21.0 | 1,927 / 20.9 | – |

The image terms pass except the negative of `s / 13` (both deepest negatives are at 14.7′ from
the centre). The three difference terms fail in both arms, the on-source rms by 3.0 and 3.4 times
the limit and the largest difference by 3.9 and 4.1 times. The largest differences are on the
bright source: `s / 13` −4.06 mJy/beam at 1.4′ from the centre, where the control has
60.1 mJy/beam (−6.8 %); `s / 6` +4.27 mJy/beam at 0.2′, where the control has 208.9 (+2.0 %).
Wall times are single runs on a shared host at different loads: no timing claim.

**Outcome, by the rule frozen in section 3: both fail; null; N7 closed.** A lattice on the
centres of the large scales changes the ESO 137-006 image more than a rounding-level change
does (against the yardstick itself: 4.5 and 5.1 times on source, 5.9 and 6.2 times at the
maximum, 1.6 and 1.8 times off source), so the coarse-grid arithmetic of section 4 is not built. The simulated sky (3b) did
not show this: its arms were at 0.17 to 0.43σ on source and 2.3 to 4.7σ at most.

**Components / sub-minor loops per scale** (rule 3).

| arm | 0 px | 13 px | 26 px | 52 px | 103 px | 207 px | 414 px | 827, 1654 px |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `d_s`, rule 13 | 1 | 1 | 2 | 4 | 4 | 8 | 16 | 32, 64 |
| `d_s`, rule 6 | 1 | 2 | 4 | 8 | 16 | 32 | 64 | 128, 256 |
| control | 388,426 / 366 | 15,339 / 83 | 18,164 / 94 | 16,102 / 94 | 19,251 / 77 | 10,622 / 70 | 1,734 / 25 | 0 / 0 |
| `s / 13` | 356,780 / 424 | 14,863 / 82 | 16,940 / 98 | 13,376 / 95 | 18,449 / 81 | 9,344 / 71 | 1,481 / 27 | 0 / 0 |
| `s / 6` | 394,324 / 370 | 15,946 / 76 | 19,457 / 94 | 14,821 / 85 | 19,750 / 80 | 10,305 / 64 | 1,715 / 25 | 0 / 0 |

No scale's loops rise by more than 20 %. Largest: `s / 13` scale 0 +16 % (366 to 424), +8.5 % in
all; `s / 6` 103 px +3.9 %, −1.9 % in all. Model flux per scale, control / `s / 13` / `s / 6`,
Jy: 52 px 16.28 / 16.65 / 15.74; 103 px 21.53 / 20.53 / 23.53; 207 px 13.93 / 14.68 / 12.55: the
lattice moves 1 to 2 Jy between the large scales at an unchanged sum.

**Departures from section 3, all dated 2026-12-07 and post hoc to the frozen rule.**

- Host and data: nash, not glacier, and the calibration of arm B of
  [selfcal-warm-start.md](selfcal-warm-start.md), not 4c's masked rerun. The yardstick numbers
  are 4c's, from glacier's data; this control's ring is 19.84 µJy/beam (std; MAD 19.79) against
  19.72 (std; MAD 19.68, the number 4c printed) for 4c's f64 run.
- On source: 4c's mask was not archived. Here "on source" is the control's restored image above
  4σ (1.00 % of the pixels). That definition gives 0.107σ, 1.04σ and 34.8σ on 4c's own pair
  (`yardstick-score.json`; 4c printed 0.109, 1.03, 34.8), so it is 4c's to 2 %; 4σ was picked from 3, 4 and 5σ for that
  agreement (3σ gives 0.80σ on source for 4c's pair, 5σ 1.14σ). The yardstick pair read for this
  is glacier's `D:/rang/outputs/20261205-eso137-masked/{pair2-f64,yard-f64,pair2-f32}`; the arms
  were under nash's `~/rang-data/outputs/20261206-imager-next/lattice/` (images deleted after
  scoring, reports and logs kept in the archive). With the union of
  the control's saved automatic masks instead (0.18 % of the pixels) the arms are at 0.40σ / 7.1σ
  (`s / 13`) and 0.45σ / 7.9σ (`s / 6`): fail as well.
- Precision is the default (f32 since 2026-12-06), not given on the command line.
- Not in the same hour: the arms waited for the lock in between (control 14:01 to 14:36, `s / 13`
  done 16:33, `s / 6` done 17:36 SAST). One binary, one MS copy; the image terms do not depend on
  the hour.
- `-save-masks` was added to every arm, for the mask definition above.

## 4. If stage 0 passes: the build (not built: stage 0 failed, section 3c)

Compact convolvers at `n / d` for shapes of scale >= 4d (the spectrum of the shape truncated at
the coarse Nyquist; the dropped power is stated per scale as `dropped_rms` does today); coarse
twice-convolved PSFs sampled from the full spectrum; lattice selection in the sub-minor loop; the
memory estimate. Checks: a unit test that the coarse maps equal the full maps at lattice points
within the transform's rounding; the stage 0 arms repeated with the real code against the
lattice-mask arms (same picks expected up to rounding); then a same-hour timing pair. The default
changes only on an owner decision, as for f32.

## 5. For the coordinator

Branch `coarse-scales` (from `2bdf6177`): the note's section 3a (committed before the code), the
flag and its tests, section 3b. Opt-in research flag, same bytes without it; no pipeline key, no
default changes. Left to do for stage 0: the three ESO 137-006 arms at 4800² × 6 with 4c's
settings (control, `-multiscale-lattice 13`, `-multiscale-lattice 6`; 15 to 25 minutes each on 8
slots, another host), scored by rule 2. Expect the off-source difference term to be the tight
one (section 3b, post hoc). The scripts in `research/results/coarse-scales/` take `CS_OUT` and
`CS_MS`; `score.py` is rule 1 only.

2026-12-07, branch `coarse-scales-rule2` (from `612a5731`, note and results only, no code): the
ESO 137-006 arms ran on nash and both rules fail rule 2 (section 3c). N7 is closed as a null by
the frozen rule. `-multiscale-lattice` stays a research flag for now; it has no further use, and
removing it (`multiscale.rs`, `cli.rs`, two unit tests, the CHANGELOG and CLI lines) is a small
separate change, the coordinator's call. Checks run: ruff on the new script and the three licence tests; not
`check_all`, no code changed. `research/STATE.md` still says stage 0 is open (its line of
2026-12-07): the null goes there at the merge.
