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

*Dated amendment, 2026-12-22, before any code or run:* `p` is the smallest even
size with no prime factor above 7 that is at least `ceil(1.1 n)` (2,268 at `n` =
2,048; radler's own 2,254 = 2 · 7² · 23 has a factor 23, slow in rustfft). The
larger grid wraps less, so it sits between radler's update and the exact one.
The rules below are unchanged.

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

## Results (2026-12-22, container, branch `claude/project-thread-ohvlc5`)

Build from main 00030d25 plus this option (window grid `p` = 2,268 at `n` = 2,048).
Runs in this order: disc default, option, option, default; point default,
option. Truth error (Q2) uses the MFS restored image against the truth model
convolved with that image's restoring beam (BMAJ, BMIN, BPA from its header).

| run | run total s | resync beam s | wall s | residual MAD Jy | Q2 rms Jy | model flux Jy | cycles | peak GB |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| disc default 1 | 198.1 | 78.7 | 228.5 | 2.0614e-5 | 2.1088e-5 | 59.0698 | 6 | 4.88 |
| disc default 2 | 188.6 | 73.7 | 218.4 | 2.0614e-5 | 2.1088e-5 | 59.0698 | 6 | 4.87 |
| disc option 1 | 157.3 | 39.7 | 186.7 | 2.0474e-5 | 2.0940e-5 | 59.0653 | 6 | 4.20 |
| disc option 2 | 147.4 | 36.8 | 177.1 | 2.0474e-5 | 2.0940e-5 | 59.0653 | 6 | 4.20 |
| point default | 56.7 | 16.5 | 87.1 | 9.9637e-6 | 9.9699e-6 | 10.1039 | 6 | 3.52 |
| point option | 44.6 | 7.5 | 72.4 | 9.9636e-6 | 9.9698e-6 | 10.1039 | 6 | 3.00 |

(Truth flux: disc 58.869 Jy, point 10.104 Jy.)

| rule | reading | verdict |
|---|---|---|
| S1 run total ≤ 0.85× | 152.35 / 193.35 = **0.788** | pass |
| S1 resync beam ≤ 0.5× | 38.25 / 76.2 = **0.502** (pairs 0.504, 0.499) | **fail by 0.002** |
| Q1 residual ≤ 1.05× | disc 0.993, point 1.000 | pass |
| Q2 truth error ≤ 1.05× | disc 0.993, point 1.000 | pass |
| Q3 flux within 1 % | disc −0.008 %, point +0.0001 % | pass |
| Q4 cycles ≤ default + 1 | 6 and 6 on both | pass |
| Off byte-identical | 45/45 FITS equal to main | pass |

**Verdict as frozen: null**, on the resync-beam part of S1 alone, which misses
by 0.4 % of its bound; the run-CPU part (the purpose) and every quality rule
pass. Why the resync gains only 2× and not the 3.3× of the grid area: the row
inverse still runs `n/2` transforms (now of 2,268 instead of 4,096), and a
2,268-point transform (2² · 3⁴ · 7) costs more per point in rustfft than a
power of two. Not merged under this rule; the owner decides (section below).

## Owner decision (2026-12-22, post hoc)

Gijs chose "Merge opt-in anyway" on the question whether to merge although
the resync-beam bound missed by 0.4 %. The option merges off by default with
a row in `batch-list.yaml`; no claim is made. The batch run on nash (timing,
and WSClean 3.7 multiscale on the same MS as the oracle) reads it.


## Amendment 1, 2026-12-23: the batch reading, frozen before the first batch run that holds the option

Written before any full-size run with `-minor-psf n`. The batch runner reads
harm only (`batch-run.md` sections 1 and 3); this section is the note's own
rule for the `on-minor-psf-n` arm, read by the session that owns the note.

**Pair.** The weekly ESO 137-006 entry (`batch-set-nash.yaml`, multiscale,
config B): arm `on-minor-psf-n` against arm `defaults` of the same batch run,
same commit, same MS copy, same host (nash), on the entry's final image. The
`defaults` arm is the plain control. No arm is rerun to improve a reading.

**Quality (all must hold).**
- **B1 harm:** the runner's reading is not worse (ring rms 12-25' at most
  1.02x, residual rms inside 10' at most 1.05x of `defaults`).
- **B2 compact flux:** each of the runner's 20 brightest compact sources of
  `defaults` within 1 % of `defaults`' pixel, and their median ratio within
  0.995-1.005.
- **B3 total flux:** total model flux of the final image within 1 % of
  `defaults`'.
- **B4 restored difference:** rms of (arm − `defaults`) restored MFS image
  inside 10' at most 0.10 sigma, sigma being 1.4826 times the MAD of the
  `defaults` residual there.
- **B5 cycles:** major cycles of every imaging step at most `defaults`' plus one.

**Cost (the purpose).**
- **B6:** the imaging stages' process CPU of the arm at most 0.85x
  `defaults`'. Wall and peak RSS are reported, not read. Single pair, so the
  reading is labelled one sample.

**Decision.** B1-B6 all hold: the claim "same images at at most 0.85x imaging
CPU on ESO 137-006" is recorded and the default question goes to the owner.
B1-B5 hold and B6 misses: null on speed, stays off, row removed. Any of B1-B5
fails: null on quality, stays off, row removed, recorded here. A WSClean 3.7
multiscale run on the same MS is reported beside it where the batch run has
one; it is not gated here.

## Removed (2026-12-25, owner decision)

The option was removed before any release, and before a batch run read Amendment 1. Its reasoning above, that the
approximation "only steers the minor loop between major cycles", does not hold for a deep clean without a mask. The PSF cut to
the image's size is not positive semidefinite, so components can raise the misfit, and the loop can run away before a
major cycle corrects it. That cause was shown for the same cut in the Högbom loop (`-fast-subminor`, issue #674). For this
option the same symptom was measured, but the eigenvalues were not.

The case, on the simulated MS that `make_ms` of `tests/test_gemclean_report_determinism.py` writes, built from main e2e38082:

```sh
python -m snel.gemclean -name img -size 256 256 -scale 30asec -weight briggs 0 -niter 20000 -mgain 0.8 \
  -threshold 0.002 -multiscale -minor-psf n -no-update-model-required -j 4 x.ms
```

| image, threshold | arm | model flux (Jy) | components | stop | final misfit |
|---|---|---:|---:|---|---:|
| 256², 2 mJy | `-minor-psf n` | **16.146** | 1,497 | Threshold | 0.01434 |
| 256², 2 mJy | default | 4.179 | 634 | Threshold | 0.00124 |
| 128², 2 mJy | `-minor-psf n` | 6.430 | 20,000 | Components | 0.36744 |
| 128², 2 mJy | default | 3.987 | 644 | Threshold | 0.00128 |

The first row reports success. At 5 mJy the option's flux was within 2.2 % of the default's at both sizes. The rules above
were read with `-auto-mask 5` only, never on a deep clean without a mask.

`gemclean` and the configuration check now refuse `-minor-psf`, with either value.
