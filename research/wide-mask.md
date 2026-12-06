# Wide islands, a breizorro mask and no negative components on ESO 137-006

2026-12-06. Status: **proposed; protocol frozen before any run.** Item (d) of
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

## 3. Measured

Not run.
