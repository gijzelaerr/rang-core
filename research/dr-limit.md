# What limits the ESO 137-006 image: the negatives are in the model

2026-12-06. A diagnosis of existing images; nothing was run and no code
changes. Status: **measured** for sections 1 to 3, **proposed** for section 4.

Images: the final selfcal images of
`D:/rang/outputs/20261205-eso137-masked/run-single` (f32 minor loop,
automatic masks, `gemclean-step5.exe`) and of
`D:/rang/outputs/20261205-eso137-showcase/lband/run` (f64), both
`-size 4800 4800 -scale 1.5asec -weight briggs -0.5 -channels-out 6
-join-channels -fit-spectral-pol 3 -auto-mask 4.0 -auto-threshold 1.0
-multiscale -mgain 0.8`. Script:
`research/results/dr-limit/diagnose.py IMAGE_PREFIX 6 OUT.json` (3 s);
results `research/results/dr-limit/eso137-{run-single,f64}.json`.

## 1. Result

| | f32 run | f64 run |
| --- | --- | --- |
| peak, σ (MAD, 12-25' ring of the residual) | 240.9 mJy, 19.72 µJy | 240.9 mJy, 19.79 µJy |
| peak / σ | 12,200 | 12,200 |
| deepest restored negative | −736 µJy (−37σ) at 14.7' | −727 µJy (−37σ) at 14.7' |
| peak / deepest negative | 327 | 331 |
| residual at that pixel | +29 µJy | −4 µJy |
| restored model at that pixel | −766 µJy | −722 µJy |
| model, total | 66.26 Jy | 66.31 Jy |
| model, negative part | −8.16 Jy | −8.03 Jy |
| model, minimum pixel | −14.1 mJy | −14.2 mJy |

- The image is not limited by its residual. Within 15 to 900 arcsec of the
  core the MFS residual is 1.1 to 1.2σ, and about the core its even and odd
  parts are equal (17.4 and 16.9 µJy against 17.2 for noise alone).
- **All ten deepest restored negatives (−10 to −37σ) are the restored
  model.** In the f32 run the residual at each lies between −15 and +29 µJy
  (within 1.5σ); the model convolved with the beam supplies −225 to
  −766 µJy. The f64 run shows the same: the three off-axis places, the bowl
  and the deepest places inside the source coincide.
- The model holds −8.1 Jy in negative components against +74.4 Jy positive
  (11 % of the positive flux), in 6.6 million pixels.
- Three kinds of place:
  - next to a compact or barely resolved off-axis source, 1.6 to 2.7 beams
    from the peak: −736 µJy by a 123 mJy source at 14.7' (0.60 % of the peak;
    the source is resolved, 207 mJy of model within 3 beams), −352 µJy by
    127 mJy at 6.7' (0.28 %), −268 µJy by 59 mJy at 23.1' (0.45 %);
  - inside ESO 137-006 within 2.5' of the core, −207 to −347 µJy, 0.09 to
    0.14 % of the core peak, with 2.0 to 84 mJy of negative model within
    3 beams;
  - one bowl with no source: −260 µJy at 3.7', no positive model within
    3 beams, −1.9 mJy of negative model.

## 2. What the tables do not show

- **No trend with off-axis radius.** For the 19 brightest isolated compact
  sources (4.3 to 127 mJy) the deepest negative within 6 beams over the
  peak has a rank correlation of −0.13 with radius; median 1.17 % inside
  10', 1.24 % outside. Below about 20 mJy that ratio is the noise: a 3σ
  minimum alone gives a median of 0.73 %. Only the two sources above 50 mJy
  carry a signal, so direction dependence is neither shown nor excluded.
- **The residual around those sources is noise:** 0.97 to 1.47σ between 1
  and 6 beams, even and odd parts equal within 0.3σ, correlation with the
  PSF between −0.11 and +0.11. No amplitude-like (PSF-shaped) or phase-like
  (odd) pattern is left in the residual; whatever was there went into the
  model.
- **The channel residuals say nothing more than the MFS residual.** Near the
  core they are 2 to 3 times their far rms (ch 0: 406 against 131 µJy; ch 5:
  87 against 45), zero mean, 5 to 8 × 10⁻⁴ of the channel peak. The MFS
  residual is exactly their weighted sum (weights 0.045, 0.159, 0.094,
  0.250, 0.243, 0.208; remainder 0.000 µJy), so the excess cancels across
  channels: it is the misfit of the third-order spectral polynomial over
  29 Jy of extended emission, not a gain floor. It does enter the
  per-channel model that selfcal predicts from.
- **Averaging.** With 1.672 MHz channels and 8 s steps the expected peak
  loss is 0.26 % at 5', 1.0 % at 10', 2.3 % at 15', 6.0 % at 25' (bandwidth;
  time is a tenth of that). The negative by the 23.1' source lies 1° from
  the radial direction, the one by the 6.7' source 47° from it. Radial
  smearing of a source cleaned with an unsmeared PSF is a candidate for the
  first, not the second.

## 3. Reading

The deepest negatives were once in the residual: CLEAN found them (the
minor loop takes peaks of either sign unless `-no-negative` is given) and moved them into the model, so
the restored image keeps them and every selfcal round predicts them. Whether
they are calibration artefacts fitted as sky, radial smearing, or the
multiscale loop compensating for shapes wider than the emission is not
separated here; the three kinds of place in section 1 need not share a cause.

## 4. Proposed (not run)

1. Item (d) of the 2026-12-06 list (wide-island mask with
   `-fits-mask-scales`, and a breizorro mask) gets two more terms from this
   note: the negative model flux and the deepest restored negative, beside
   image rms and peak fluxes.
2. One arm with `-no-negative` (it exists; radler's
   `allow_negative_components = false`) in the selfcal rounds and the final
   image, through `image.extra_args`, scored by gain differences, residual
   rms and the same two terms. No new code. It separates "selfcal locks the negatives in" from "they are in
   the data".
3. `-wgridder-accuracy 1e-4` against `1e-6` on the final image only, for the
   0.3 to 0.6 % negatives by the off-axis sources (gridding error of that
   size is not expected, so a null is the likely outcome).
4. The 14.7' source imaged from the unaveraged data (208.98 kHz) in a small
   facet, for the smearing reading.

## For the coordinator

- Note and script only; no code, no result changes. Branch `dr-limit`.
- The showcase image's deepest negatives are CLEAN components, −8.1 Jy of
  them, not residual; worth a line in the ESO 137-006 showcase caveats if
  the image is shown as science-grade.
- Items 1 and 2 of section 4 would run on nash inside item (d)'s arms, no
  extra full run beyond one positivity arm.
