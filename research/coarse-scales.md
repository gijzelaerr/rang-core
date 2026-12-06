# Rang: large multiscale scales on coarse grids (N7)

Status, 2026-12-06: **proposed.** Nothing built, nothing measured. Follows
[speed-research-2.md](speed-research-2.md) N7 and its stage 0 (section 4a). No novelty claim:
multi-resolution CLEAN is Wakker and Schwarz (1988); the question is only whether GeMClean's
sub-minor loops can use it without changing the image more than rounding does.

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

## 4. If stage 0 passes: the build (weeks, not started)

Compact convolvers at `n / d` for shapes of scale >= 4d (the spectrum of the shape truncated at
the coarse Nyquist; the dropped power is stated per scale as `dropped_rms` does today); coarse
twice-convolved PSFs sampled from the full spectrum; lattice selection in the sub-minor loop; the
memory estimate. Checks: a unit test that the coarse maps equal the full maps at lattice points
within the transform's rounding; the stage 0 arms repeated with the real code against the
lattice-mask arms (same picks expected up to rounding); then a same-hour timing pair. The default
changes only on an owner decision, as for f32.

## 5. For the coordinator

Proposal only. Stage 0 needs the lattice restriction written first (a per-scale mask
intersected with the mask in force, automatic masks included; about a day), then three full-size
images (15 to 25 minutes each on 8 slots) and three on the simulated sky.
