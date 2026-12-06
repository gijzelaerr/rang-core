# ESO 137-006 L band: selfcal with a clean mask (rerun of the showcase)

Status: **run 1 measured, negative** (not quicker, off-source rms 7 % higher);
**diagnostic measured**: the masked selfcal calibrated the same as the baseline.
Run 2 not run; its settings are open (see the end); its decision
rule was written on 2026-12-06, before run 2 and after run 1, so for run 1 every
comparison here is post hoc.

Reason for the rerun: Landman, 2026-12-05, on the showcase image
(`research/eso137-showcase.md`): use a clean mask before selfcal (breizorro);
the unmasked model had wide-field haze.

## Runs

| | baseline (showcase) | run 1 (masked) |
| --- | --- | --- |
| root | `D:/rang/outputs/20261205-eso137-showcase/lband` | `D:/rang/outputs/20261205-eso137-masked` |
| config | `config.yaml` | `config-masked.yaml` |
| rang | main at the showcase | branch `breizorro-mask` (58a1ebea), gemclean of `speed-research-2` (b0548d36, byte-identical images to main on the cut) |
| MS | deleted after the run | rebuilt by the showcase recipe, 73 GB, 1,164 s |
| mask, image 1 | `-auto-mask 6` | `mask-t6.5.fits`: `rang-core mask` at 6.5 sigma on the showcase's round-1 image, 251,388 px (1.09 %) |
| mask, images 2, 3, final | `-auto-mask 5, 4, 4` | `rang-core mask` at 6.5 sigma on the previous image, dilate 2, holes filled: 468,449, 215,434, 225,100 px |
| cut-off | 3, 2, 1.5, 1 sigma | the same |

Everything else is the showcase's: 4800 x 4800 at 1.5", Briggs -0.5, 6 channels
joined, multiscale, the same DI solutions route, 8 shared slots on glacier.
Not one protocol: run 1 took its first mask from the baseline's round-1 image.

## Run 1, measured

Wall seconds (8 shared slots, other jobs on the host, so +-3 % is noise):

| stage | baseline | run 1 |
| --- | --- | --- |
| selfcal, all | 6,195 | 6,898 |
| image 1 | 1,173 | 1,141 |
| image 2 | 1,411 | 1,441 |
| image 3 | 1,490 | 1,515 |
| final image | 1,628 | 2,307 |

Flag 248.7 s, calibrate 218.0 s, apply 99.6 s in run 1.

Final image (rms: MAD in the 12'-25' ring of the residual, as the showcase):

| | baseline | run 1 |
| --- | --- | --- |
| rms, uJy/beam | 19.79 | 21.13 |
| peak / std | 12,150 | 10,996 |
| peak, Jy/beam | 0.24094 | 0.24081 |
| deepest negative, mJy/beam | -0.727 | -0.494 |
| residual rms inside run 1's final mask, uJy | 21.5 | 10.9 |
| residual rms inside 10', uJy | 23.5 | 32.9 |
| residual peaks > 5 sigma outside the final mask | 14 | 602 |
| the same > 8 sigma | 0 | 51 |
| model flux, Jy | 66.31 | 70.68 |
| model flux beyond 10', + / - Jy | +11.68 / -6.68 | +13.04 / -4.39 |
| components | 432,331 | 475,344 |
| major cycles | 7 | 7 |
| peak memory, GiB | 25.6 | 25.1 |

Ring rms per image: 31.85, 22.56, 22.66, 21.13 uJy (baseline 27.44, 21.8, 20.3,
19.79). Image 1 has the same data in both runs, so its 16 % comes from the mask
and depth alone, not from calibration: 567 peaks > 5 sigma left outside the mask
against 220.

## Why

1. **Higher rms: faint sources left in.** The baseline's `-auto-mask 4` cleans
   every peak above 4 sigma anywhere, then to 1 sigma inside what it found. A
   6.5 sigma mask from an earlier image never admits the 4-6.5 sigma sources:
   602 of them stay in the final residual with their sidelobes.
2. **Slower final image: a 1 sigma clean with no staging.** With a FITS mask
   the cut-off is 1 sigma inside the mask from the first cycle. Cycle 6 alone
   took 260,356 components, about 1,050 s. Images 1-3 cost the same as the
   baseline within noise.
3. **Haze not removed.** The mask confines component centres only. Scales up
   to 827 px were used (651 components) and legitimately reach outside the
   mask; model flux beyond 10' did not drop.
4. Not from the mask: the twice-convolved PSFs are rebuilt 544 times (357 s)
   in run 1's final image and 485 times in the baseline's. One is 1.1 GB and
   the default cache holds three of eight. `-multiscale-cache-gb` trades about
   6 GB for most of that time, with the same bits.

What did improve: the residual inside the source halved and the deepest
negative went from -0.73 to -0.49 mJy/beam.

## Diagnostic, measured

The calibrated data of run 1 imaged with the baseline's final settings
(`-auto-mask 4 -auto-threshold 1`), `diag-automask/` in run 1's root. It
separates calibration from clean depth.

| | baseline | run 1 data, baseline imaging |
| --- | --- | --- |
| rms, uJy/beam | 19.79 | 19.68 |
| peak / std | 12,150 | 12,246 |
| peak, Jy/beam | 0.24094 | 0.24144 |
| deepest negative, mJy/beam | -0.727 | -0.717 |
| residual peaks > 5 sigma outside run 1's final mask | 14 | 7 |
| model flux, Jy | 66.31 | 66.44 |
| components, major cycles | 432,331, 7 | 429,353, 7 |

Wall 2,354 s with the per-loop trace on (the trace searches every scale every
loop), so not a timing.

**Reading.** Selfcal on masked models calibrated the same as selfcal on
auto-masked models: 0.5 % in rms and 0.8 % in peak/std, inside what one run can
resolve. Run 1's deficit was clean depth in its images, not its gains. On this
field the mask before selfcal is neither a quality gain nor a speed gain; the
haze question is a deconvolution one (scales reaching outside the mask), not a
calibration one.

## Run 2, proposed

Decision rule, frozen 2026-12-06 before run 2:

- **Same or better**: ring rms <= 20.2 uJy/beam (baseline + 2 %), peak/std >=
  11,900 (baseline - 2 %), deepest negative no deeper than -0.727 mJy/beam,
  at most 30 residual peaks > 5 sigma outside the final mask.
- **Much quicker**: selfcal wall <= 4,130 s (1.5x) on 8 shared slots of glacier,
  same grid and channels. Between 4,130 s and 5,900 s: quicker, not much.
- Report every image's wall time, components and ring rms, and any arm dropped.

Not run. After the diagnostic a second selfcal cannot pass "much quicker" by
settings alone: the four images are 92 % of selfcal and 84 % of an image is
the multiscale minor loop, which a mask does not shorten at equal depth. The
time is in the imager (`research/speed-research-2.md`, stage 0, branch
`speed-research-2`). A run 2 that keeps the rule would use a deeper mask (4
sigma, as the auto-mask) with that branch's imager.
