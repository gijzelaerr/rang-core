# Scale-selective positivity in multiscale CLEAN (issue #419): proposal and frozen rule

2026-12-15. Status: **measured on the cut 2026-12-15: no difference that matters (section 6).** Proposed and frozen before the code: this commit is the first on branch
`no-negative-scale-419`. Changes after this commit are dated and labelled post hoc.

## 1. Hypothesis

On ESO 137-006 the deepest negatives in the image (−10 to −37σ) are negative CLEAN components,
mostly on broad scales: −8.1 Jy of model against +74.4 Jy (research/dr-limit.md). With radler's
`-no-negative`, which makes every scale positive, the clean did not converge: 766 Jy of model and
5.9× the residual near the source (research/wide-mask.md, arm M4). Compact negatives are needed to
fix the PSF sidelobes of point sources, and broad negatives are mostly a bowl that the clean dug
itself. Making only the broad scales positive should remove the bowls and keep the convergence
that signed compact components give.

## 2. Option

`gemclean -multiscale -no-negative-from-scale S`. On scales whose size (the scale in pixels, as in
`-multiscale-scales`) is at least S, the clean works as `-no-negative` does on every scale: signed
peaks, positions at or above the threshold, and a signed sub-minor maximum. Scale 0 and the scales
below S stay signed. S is in pixels, or in beams with the suffix `beams` (for example `4beams`),
where a beam is the theoretic beam size in pixels that the automatic scales are built from. Scale 0
is always signed, so `S` must be positive. Off by default, and byte-identical when off. Giving
`-no-negative` as well makes every scale positive, as it does now.

## 3. Cut and frozen rule (stage 0, synthetic, cloud)

Script: `research/results/no-negative-scale-419/sim419.py`. A MeerKAT-like field, imaged in the
image plane through `rang._core.multiscale_image`:

- uv coverage of 64 antennas (48 inside 1 km, 16 out to 4 km, seed 419), an 8-hour track at
  declination −60°, 1.28 GHz, natural weights. The PSF is the 2n × 2n transform of the sampling.
  n = 512 with 3" pixels, a 25.6' field.
- Sky: two elliptical Gaussian lobes (FWHM 4' × 2' and 3' × 1.5', 1.0 and 0.6 Jy), a 0.3 Jy
  compact core, a 0.15 Jy halo of FWHM 10', and 40 point sources of 1 to 50 mJy at seeded positions.
  Noise from complex Gaussian visibilities on the sampled cells, scaled to 50 µJy/beam rms.
- Clean: automatic scales for the fitted beam, gain 0.1, sub-minor gain 0.2, scale bias 0.6, no
  mask beyond an 8-pixel border, threshold 1σ (as `-auto-threshold 1.0`), at most 25 major cycles
  and 200,000 components.
- Arms: A0 signed (the default), A1 `-no-negative`, A2 `-no-negative-from-scale 4beams`. Recorded,
  no rule: A2 at 2 and 8 beams.

Terms, each computed against the truth. The restoring beam is a Gaussian fitted to the PSF's main
lobe.

1. Residual rms inside the 8-pixel border.
2. Negative model flux.
3. Deepest restored negative more than 3 beams from any source above 5σ in the restored truth.
4. Error of the restored model against the restored truth: rms over the image, and the flux of
   the lobes and halo inside their 1 % contour.
5. Peak of each point source in the restored image, against A0's.
6. Model flux, components, major cycles, how the clean ended, and wall time (information).

A2 **passes** when every one of these holds:

- (1) is at most 1.05× A0's;
- (2) is at most half of A0's in size;
- (3) is at most 0.75× A0's in size;
- (4) the rms is at most 1.02× A0's;
- (5) every point-source peak is within 1 % of A0's;
- the clean ends normally or stalls, with model flux within 10 % of the truth.

A2 **fails** when (1) or (4) is above its bound, or the clean diverges. Otherwise the result is
**no difference that matters**. If A1 also passes, the cut does not reproduce the M4 failure and
the result is reported as such.

A pass sends the host stage, section 4, to glacier or nash. A fail or a null closes the proposal
with this note, and the option stays in the code only if the coordinator wants it.

## 4. Host stage (not run here)

This repeats `research/wide-mask.md` section 2 with an arm M5, `-auto-mask 4.0
-no-negative-from-scale 4beams`, on the same data and command, scored on that section's terms
against M0 with its rules. If M5 is better than M0, selfcal-warm-start's frozen gate follows
(research/selfcal-warm-start.md) with the option in every round's image. A default change needs a
second field and the owner.

## 5. Claim at the batch run

The merge makes no claim. A batch-list row `no-negative-scale` adds `-no-negative-from-scale
4beams` to `image.extra_args` on the batch set's multiscale images. It is read with this note's
terms 1 to 3 on real data (residual robust rms, negative model flux, deepest restored negative).

## 6. Measured on the cut (2026-12-15, after the rule): no difference that matters

`python sim419.py OUT` in the cloud container, branch `no-negative-scale-419` on main 16f2cf81,
seed 419. Archive: `research/results/no-negative-scale-419/` (`sim419.py`, `score.json`). The
fitted beam is 5.39 pixels (FWHM), the truth 2.546 Jy. Every arm cleans in 6 to 8 s.

| term | A0 signed | A1 `-no-negative` | A2 4 beams | A2 2 beams | A2 8 beams |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1 residual rms, µJy | 26.33 | **53.81** | 26.48 | 26.48 | 26.36 |
| 2 negative model, Jy | −0.1669 | 0 | **−0.1683** | **−0.1683** | **−0.1633** |
| 3 deepest negative far from sources, µJy/beam | −205.5 | **−187.6** | **−204.5** | **−204.5** | **−204.3** |
| 4 restored error rms, µJy/beam | 35.79 | **58.46** | 34.52 | 34.52 | 35.04 |
| 5 point peaks, largest difference from A0 | – | **11.2 %** | 0.80 % | 0.80 % | 0.44 % |
| model flux, Jy (truth 2.546) | 2.400 | 2.996 | 2.434 | 2.434 | 2.420 |
| components; major cycles | 49,537; 3 | 44,925; 8 | 50,120; 2 | 50,120; 2 | 49,737; 2 |
| verdict | | fail | no difference | no difference | no difference |

Bold: the term misses its bound.

**Verdict by section 3: A2 is no difference that matters.** It passes terms 1, 4, 5 and 6 (the
restored error is 3.5 % lower), but it does not halve the negative model or the deepest negative.
A1 fails, as M4 did on ESO 137-006: twice the residual, 18 % too much model flux. So the cut
reproduces the `-no-negative` failure, but not the case for the option.

**Reading (post hoc).** The cut has no broad negative bowl to remove. Per scale, A0's net flux is
+0.78 Jy on scale 0 and −0.003, +0.16, +1.24 and +0.23 Jy on the scales of 21.6, 43.1, 86.3 and
172.6 pixels. Almost all of A0's −0.167 Jy of negative model is on scale 0, which every A2 arm
leaves signed. ESO 137-006's negatives sit mostly on broad scales (research/dr-limit.md), and this
cut, with the full uv coverage of an 8-hour track and no calibration error, does not make them. 2
and 4 beams give the same scales above the bound (21.6 pixels is 4.0 beams), so those two arms are
the same run.

By section 3, the null closes the proposal at stage 0, and no host stage is asked for. The option
stays in the code, off by default and byte-identical off (the Rust test `no_negative_from_scale`
checks this), because the cut does not test the case that motivated it. Whether to run section 4
on ESO 137-006 anyway is the coordinator's call. No batch-list row is added.
