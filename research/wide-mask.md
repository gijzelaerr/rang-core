# Wide islands, a breizorro mask and no negative components on ESO 137-006

2026-12-06. Status: **measured 2026-12-07, null: every arm worse than the automatic mask (section 3).** Protocol frozen before any run. Item (d) of
the 2026-12-06 imager list. Changes after this commit are dated and labelled
post hoc.

## 1. Why

- `research/mask-scales.md`: a 4σ threshold mask with `-fits-mask-scales`
  kept the model inside the mask but left the lobes' diffuse emission
  uncleaned (residual rms 1.23×); a mask that bounds the shapes needs islands
  as wide as the emission.
- `research/eso137-masked-rerun.md`: masks before selfcal calibrate the same
  as automatic masks (0.5 % in rms); the difference is in the deconvolution,
  so this test images one calibrated data set.
- `research/dr-limit.md`: the image's deepest negatives (−10 to −37σ) are
  negative CLEAN components, −8.1 Jy of model against +74.4 Jy.
- Landman, 2026-12-05: a clean mask (breizorro); the unmasked model had
  wide-field haze.

Hypothesis: a mask whose islands cover the diffuse emission, with scales
bounded by it, removes the negative model and the haze without leaving
emission in the residual.

## 2. Protocol

Data: the calibrated data of arm B of `research/selfcal-warm-start.md` on
nash (`CORRECTED_DATA` after its last round), in this task's own run root.
Every arm is B's final-image command (4800², 1.5", Briggs −0.5, 6 channels
joined, `-fit-spectral-pol 3`, `-multiscale`, `-mgain 0.8 -nmiter 25
-auto-threshold 1.0`, f32 minor loop), the binary of main at the run, 8
slots under nash's lock, `nice -n 19 ionice -c3`, one at a time. Only the
mask arguments differ:

| arm | mask arguments | mask |
| --- | --- | --- |
| M0 | `-auto-mask 4.0` | automatic (B's final image, rerun with this binary) |
| M1 | `-fits-mask m1.fits` | `rang-core mask M0-image -t 4 --dilate 2 --fill-holes` (breizorro's pixels) |
| M2 | `-fits-mask m2.fits -fits-mask-scales` | m1 merged with `rang-core mask S -t 4 -b 400`, S = M0's image smoothed to 30" (`smooth.py`) |
| M3 | `-fits-mask m2.fits` | the same mask, shapes not bounded |
| M4 | `-auto-mask 4.0 -no-negative` | automatic |

Masks are made once, from M0's image; no arm is tuned after its image is
read. A mask recipe that fails to produce islands over both lobes (checked
by eye on the mask alone, before imaging) is replaced once, recorded as
such, before any of M1 to M4 is imaged.

Terms, each against M0 (`research/results/dr-limit/diagnose.py` and
`compare_runs.py` of the warm-start test):

1. ring rms (MAD, 12-25' of the residual);
2. residual rms inside 10';
3. residual peaks above 5σ within 55' and outside M0's 5σ pixels;
4. peak fluxes of the 20 brightest compact sources;
5. negative model flux, and Σ|model| outside the arm's mask where it has one;
6. the deepest restored negative;
7. total model flux, and the model flux beyond 10' (positive and negative);
8. wall time, components, major cycles (information; host nash, loaded).

An arm is **better than M0** when all hold: (1) ≤ 1.02×; (2) ≤ 1.05×;
(3) ≤ M0's + 20; (4) every peak within 1 %; (5) negative model flux at most
half of M0's in size; (6) at most 0.75× M0's in size. It is **worse** when
(1) > 1.02× or (2) > 1.05× or (4) fails. Otherwise **no difference that
matters**. Term 7 is reported, not gated: there is no truth for the diffuse
flux on real data, so "better" here means fewer negative components at equal
residual, not higher fidelity. A better arm becomes a pipeline proposal
(mask recipe or flag as a key, off by default) with a second field before
any default changes.

Cost: five images of about 30 to 40 minutes at 8 slots.

## 2a. Recipe check (2026-12-06, before any arm; glacier, 7 s)

The two mask recipes on the final image of glacier's `run-single` (the image
of `research/dr-limit.md`), to see that they give islands; no imaging.

| mask | pixels | islands | largest island | model of that image inside, + / − Jy | outside, + / − Jy |
| --- | --- | --- | --- | --- | --- |
| m1 (4σ, dilate 2, holes filled) | 536,854 (2.33 %) | 8,035 | 136,666 | +68.51 / −1.08 | +5.91 / −7.09 |
| smoothed to 30", 4σ, box 400 | 483,096 (2.10 %) | 211 | 131,837 | +68.23 / −1.15 | +6.19 / −7.01 |
| m2 (the two merged) | 725,042 (3.15 %) | 6,841 | 150,037 | +69.02 / −1.16 | +5.41 / −7.00 |

- Both m1 and m2 hold the two lobes and the jets in one island (looked at
  over the image), so the recipes stand as written.
- m1's small islands follow the ripples around the source as well as real
  compact sources; m2 inherits them.
- Of the −8.16 Jy of negative model in the automatic-mask image, −7.0 Jy
  lies outside every one of these masks, with +5.4 to +6.2 Jy of positive
  model beside it. So term 5 will fall in M1 to M3 almost by construction
  (centres are confined to the mask); the terms that decide are the residual
  ones (1 to 3) and the peaks (4).

## 3. Measured, 2026-12-07 (host nash, shared and loaded): null, every arm worse

**Verdict by section 2: M1, M2, M3 and M4 are each worse than M0.** Every arm
fails term 2 (residual rms inside 10') and term 4 (compact peaks), although
M1 to M3 do remove negative components as intended (terms 5 and 6 pass). No
pipeline proposal follows. `-no-negative` (M4) does not converge on this
field: 766 Jy of model against 66 Jy, 3 h 02 min.

Run root `nash:~/rang-data/outputs/20261206-imager-next/wide/`, data
`eso137-lband-B.ms` (a copy of the MS after arm B's last round, taken before
arm W ran), 8 slots, nice 19, one at a time. Archive:
`research/results/wide-mask/` (`score.json`, `score.py`, `arms.sh`, logs).
Masks from M0's image: m1 560,251 px, wide 495,663 px, m2 751,924 px.

**Deviations from section 2, dated 2026-12-07, post hoc.** M0 is arm B's
final image itself, not a rerun: the same command and data, so its wall time
is the in-pipeline one. The binary is the `selfcal-speed` build (5684f5ad)
that made M0, not main at the run. Term 3 counts maxima of the residual in a
5 x 5 box, as `compare_runs.py` does.

| term | M0 | M1 | M2 | M3 | M4 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1 ring rms, µJy (ratio) | 19.84 | 20.16 (1.016) | 24.59 (**1.239**) | 19.82 (0.999) | 27.74 (**1.398**) |
| 2 residual rms inside 10', µJy (ratio) | 23.48 | 29.67 (**1.264**) | 32.45 (**1.382**) | 27.49 (**1.171**) | 137.9 (**5.87**) |
| 3 residual peaks above 5σ, off source | 6 | **265** | **29** | **227** | **346** |
| 4 compact peaks, largest difference | – | **1.72 %** | **1.76 %** | **1.57 %** | **66 %** |
| 5 negative model, Jy (ratio) | −8.22 | −3.91 (0.48) | −0.79 (0.10) | −4.10 (0.50) | 0 |
| 5 Σ\|model\| outside the mask, Jy | – | 15.40 | 0.0001 | 15.11 | – |
| 6 deepest negative, µJy (ratio) | −745 at 14.7' | −523 at 14.5' (0.70) | −422 at 1.4' (0.57) | −444 at 14.7' (0.60) | −134 (0.18) |
| 7 model flux, Jy | 66.34 | 77.58 | 67.48 | 77.64 | 766.1 |
| 7 model beyond 10', Jy (+ / −) | 11.95 / −6.99 | 18.73 / −3.23 | 6.54 / −0.19 | 18.97 / −3.38 | 478.8 / 0 |
| 8 components; major cycles | 469,638; 7 | 758,460; 7 | 696,017; 6 | 803,662; 7 | 1,137,230; 10 |
| 8 wall, s; peak RSS, GiB | 2,068; – | 2,422; 22.0 | 1,672; 19.5 | 2,136; 22.0 | 10,926; 23.4 |
| verdict | | worse | worse | worse | worse |

Bold: the term fails.

**Reading (post hoc).**

- A fixed mask leaves what it does not cover: 221 to 259 more residual peaks
  above 5σ in M1 and M3, and the residual near the source rises 17 to 26 %.
  M0's automatic mask grows with the clean; a mask cut once at 4σ from M0's
  image does not.
- Bounding the shapes (M2) removes nearly all negative model (−0.79 Jy) and
  model outside the mask, at 24 % more ring rms and 38 % more residual near
  the source: the large scales cannot reach the faint emission.
- M1 and M3 put 11 Jy more into the model than M0 (77.6 against 66.3 Jy),
  6.8 Jy of it beyond 10'; with no truth this is reported, not judged.
- The compact peaks move by 1.6 to 1.8 % in every masked arm, above the 1 %
  term; B on nash against `run-single` on glacier moves them by 1.1 %
  (`research/selfcal-warm-start.md` section 4), so the term is tight but
  still failed.
- M4: without negative components the model runs away. This also closes the
  "warm start with `-no-negative`" retest named in
  `research/selfcal-warm-start.md` section 4.

**Open.** The breizorro-mask selfcal that Landman asked for (a mask per
round, remade from each round's image) is a different test from these
single final images and is not covered here.
