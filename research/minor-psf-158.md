# `-minor-psf n`: radler's image-size PSF update in the multiscale resync (#158, #133)

2026-12-22. **Proposal, frozen before the code.** Scientific work under `AGENTS.md`
Claims: it changes images, so it ships opt-in, off by default and byte-identical off,
merged on a cut with this rule read, and claimed (or not) at a batch run.

## Why

The container profile (`imaging-profile-157.md`) puts 41 % of a 2,048² multiscale
run in the resync beam: after every sub-minor loop each channel's map is made
exact with its `2n` beam, one real FFT pair on the `2n × 2n` grid
(`g5-multiscale.md`, departure 1). radler (WSClean 3.7) instead subtracts the
components convolved with the image-size PSF on a grid padded to `ceil(1.1 n)`
(`CorrectResidualDirty`, `dual-gap-541.md`): about 3.3 times less area per
transform at `n` = 2,048. On nash's fair rerun (coordinator, 2026-12-21)
snelkat's imaging took 952 s against 906 s for a tuned WSClean, at about twice
the CPU. This is the largest single CPU difference named so far.

The major cycle is exact in both arms (each cycle grids a fresh residual), so the
approximation only steers the minor loop between major cycles.

## Hypothesis

With `-minor-psf n` the multiscale resync of each channel is
`map −= W(B) ⊛ (S C)`, where `W(B)` is the channel's PSF restricted to offsets
`−n/2 ..= n/2 − 1` on both axes, `S` the scale's shape and `⊛` circular
convolution on a `p × p` grid, `p = ceil(1.1 n)` made even (radler's), as one real
FFT pair with the shape's spectrum on that grid. This cuts the run's CPU time at
equal image quality.

Not radler bit for bit: radler forms the once-convolved PSF by a circular shape
convolution on the `n × n` image; here the shape spectrum is taken on the `p`
grid. Everything else (twice-convolved PSFs, peaks, sub-minor loop, the major
cycle, the model) is unchanged.

## Scope of the first arm

- Multiscale with the Fourier resync (the default path) only; `-minor-psf n`
  elsewhere is refused with a message. `-minor-psf 2n` is the default.
- The `2n` PSF is still built (the crop, the restoring-beam fit and the
  twice-convolved PSFs read it); dropping its build is a later step (#130 null,
  #158 text).

## Cut and settings

- MS: `gemclean::sim::simulate`, sky `disc`, side 2,048, 2.0" cells, 90 dumps of
  8 s over 6 h, 8 channels from 1.30 GHz by 20 MHz, dec −40°, noise 0.01 Jy,
  seed 7 (the cut of `imaging-profile-157.md`).
- `gemclean -size 2048 2048 -scale 2asec -niter 100000 -mgain 0.8
  -auto-threshold 1 -auto-mask 5 -multiscale -channels-out 8 -join-channels
  -j 4`, with and without `-minor-psf n`, on the same build.
- Second sky for the quality rules only: `point` (50 points), same settings.
- Truth: the pixel model `sim::sky_model(sky, 2048, 7)` (an inverse crime by
  construction; it measures the deconvolver, not off-grid recovery).

## Decision rule (frozen)

Read on the cut, container (4 cores), two runs per arm, interleaved.

- **S1 speed:** `run.seconds.total` (mean of two) of the option at most 0.85 ×
  the default's, and `resync_beam` at most 0.5 ×.
- **Q1 residual:** final `residual_mad_sigma` at most 1.05 × the default's, on
  both skies.
- **Q2 truth error:** rms over the image of (MFS restored image − truth
  convolved with that image's restoring beam) at most 1.05 × the default's, on
  both skies.
- **Q3 flux:** total model flux within 1 % of the default's, on both skies.
- **Q4 cycles:** major cycles at most the default's plus one.
- **Off:** without the option, every FITS byte-identical to `main`.

All pass: merge opt-in, with a `batch-list.yaml` row (`image.extra_args:
[-minor-psf, n]`). Any fail: the arm is null, recorded here, not merged.
Container timings are indicative; nash's timing and the WSClean 3.7 oracle
(same MS, matched settings) come at the batch run.

## Results

(Filled after the run; anything added later is dated and labelled post hoc.)
