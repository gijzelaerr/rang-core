# Beam-corrected spectral index for joined channels (issue #167)

Status: **frozen 2026-12-15, before any code or run.** Sections 1-4 are not
edited after this commit; results go in section 5.

## 1. Question

MeerKAT's power beam narrows across L band (half-power radius about 0.45 deg
at 1658 MHz against 0.82 deg at 910 MHz). A spectral index fitted to the
apparent channel images is therefore biased off axis: at the 1284 MHz
half-power radius (0.55 deg) the beam alone steepens the apparent α by
about 1.2 over the band (B 0.73 at 910 MHz, 0.35 at 1658 MHz)
on top of the source's own. ra-ng writes no spectral-index map, and #166's
`image.primary_beam` gives beam-corrected channel images only. The question
is whether a per-pixel fit over #166's corrected channel images recovers the
true α across the beam.

## 2. Change

`image.alpha_pb: true` (default `false`, which writes nothing new), only with
`image.primary_beam` set and two or more output channels. After #166's files
the image stage writes `<prefix>-alpha-pb.fits` and
`<prefix>-alpha-pb-error.fits`:

- for each pixel, a weighted least-squares fit of ln I_pb against ln(ν/ν0)
  over the channel images `<prefix>-NNNN-image-pb.fits`, with ν0 the MFS
  image's frequency and the weight of a channel (S/σ)^2, where S is the
  apparent (uncorrected) value and σ that channel's residual rms (median
  absolute deviation of `<prefix>-NNNN-residual.fits` × 1.4826), so the
  weight is the inverse variance of ln S;
- a channel counts where its beam is at or above `primary_beam_limit` and its
  apparent value is above 3σ; a pixel gets a value where the MFS apparent
  image is at least `image.alpha_snr` (default 10) times the MFS residual rms
  and three or more channels count; NaN elsewhere;
- the error map is the fit's formal standard error.

The function is `rang.mosaic.alpha_pb(prefix, ...)`; the stage summary
records the files like #166's.

## 3. Check (rule frozen here)

`research/results/pb-alpha-167/sim167.py`, cloud container, synthetic only.

- **Sky:** 14 point sources at radii 0.0, 0.1, ..., 1.3 deg, position angles
  k × 360/14 deg, each moved to the nearest pixel centre (l, m on the image
  grid). 0.5 Jy at 1284 MHz, α drawn uniform on [-1.2, 0.2] per source. The
  apparent flux in each channel is S (ν/ν0)^α B(r, ν) with B the azimuthally
  averaged katbeam L-band beam (`rang.mosaic.beam_function("katbeam")`), the
  same beam the correction uses: this checks the correction and the fit, not
  the beam model.
- **Data:** the 64 antennas of `data/meerkat.itrf.txt`, Dec -30 deg, 24 dumps
  over hour angle -3 to +3 h, 8 channels at the centres of eight 107 MHz
  sub-bands of 856-1712 MHz (point frequencies, no smearing), direct DFT,
  Gaussian noise 0.031 Jy per real and imaginary part of XX and YY (about 0.1
  mJy per channel image), written with rang's own table writer.
- **Imaging:** gemclean `-size 1200 1200 -scale 8asec -taper-gaussian 30asec
  -weight briggs 0 -channels-out 8 -join-channels -niter 20000 -mgain 0.9
  -auto-threshold 3`, in two arms: A without `-fit-spectral-pol`, B with
  `-fit-spectral-pol 4`. Then #166's `pb_images` (katbeam, limit 0.005) and
  `alpha_pb` (alpha_snr 10).
- **Seeds:** 167, 168, 169 (α draws and noise).
- **Read:** α at each source's pixel, corrected (`-alpha-pb.fits`) and
  uncorrected (the same fit on the apparent channel images, done in the
  script).
- **Pass**, in each arm over the three seeds, for the sources where the beam at
  the highest channel is at least 0.1 (the gated set):
  - P1: every gated source has |α_pb - α_true| ≤ 0.1, and the median over
    the gated set is ≤ 0.05;
  - P2: the median |α - α_true| corrected is at most a third of the
    uncorrected median over the gated set.
  Sources further out are reported, not gated.

Pass in both arms ships the option, off by default, with a batch-list row
only if a batch run could read it (it changes no other output). A fail is
written up here with its cause, and nothing ships.

## 4. Not claimed

The beam model itself (azimuthal average of katbeam against the real,
parallactic-angle-rotated beam), extended sources and resolution changes
across the band, and the comparison with WSClean 3.8 `-apply-primary-beam`
(no working WSClean in the cloud container; a host read). CASA
`widebandpbcor` is not compared.

## 5. Results (2026-12-15, cloud container)

**Pass in both arms.** `out/score.json`, per-seed reads `out/s16N-{A,B}.json`.
A pilot on seed 999 (not a cut seed) checked the script end to end before the
cut.

| arm | gated sources | median abs(α_pb - α) | max | median abs(α_apparent - α) | max |
| --- | --- | --- | --- | --- | --- |
| A (no spectral fit) | 24 | 0.0005 | 0.0017 | 0.485 | 2.02 |
| B (`-fit-spectral-pol 4`) | 24 | 0.0005 | 0.0015 | 0.485 | 2.02 |

- P1 and P2 hold in both arms, by wide margins.
- The 18 outer sources per arm (beam at the top channel below 0.1, down to
  0.001) are all within 0.035 of the truth: channels below 3σ drop out of the
  fit, as section 2 says.
- The apparent index is off by up to 2.0 inside the gated set and by up to 6.6
  at 1.3 deg.
- Each gemclean run took 46-58 s on 4 cores.

**What this does and does not show.** The simulation and the correction use
the same azimuthally averaged katbeam beam, and the sources are points on
pixel centres. So the result shows three things:

- the correction and the weighted fit are right;
- joined CLEAN, with or without the polynomial fit, keeps each channel's
  apparent flux at a point source's pixel;
- the masks behave as specified.

It does not measure the beam-model error, which will dominate on real data
(section 4). It also does not cover extended emission, where the resolution
change across the band biases α. The WSClean 3.8 comparison is a host read.

**Ships:** `image.alpha_pb` and `image.alpha_snr`, off by default and out of
the stage hash at their defaults. No batch-list row: the batch run's quality
table does not read a spectral-index map, and the option changes no other
output.

## 6. The WSClean read (host glacier; rule written 2026-12-16, before any WSClean image)

Post hoc to sections 1-4: they name the WSClean 3.8 `-apply-primary-beam`
comparison as a host read but give it no rule. This rule is written before the
first WSClean image of it is made; results go in section 7.

- **Oracle:** WSClean 3.8 with EveryBeam 0.9.1,
  `rang-wsclean-everybeam:3.8-0.9.1` built from
  `tools/oracles/wsclean-everybeam/Dockerfile`. The existing
  `rang-wsclean-native:3.8` image has no EveryBeam and refuses
  `-apply-primary-beam` ("compiled without EveryBeam", checked on seed 167).
  EveryBeam's MeerKAT beam is its own model, not the azimuthally averaged
  katbeam that attenuated the simulated sky (section 3).
- **Inputs:** the three MSs of section 3 (`sim167.py make`, seeds 167, 168,
  169), regenerated on glacier; arms A and B as section 3.
- **Arms per seed and imaging arm:**
  - **G:** section 3's chain rerun on the host (gemclean, `pb_images`
    katbeam 0.005, `alpha_pb` snr 10).
  - **W:** WSClean with section 3's argv (`-size 1200 1200 -scale 8asec
    -taper-gaussian 30asec -weight briggs 0 -channels-out 8 -join-channels
    -niter 20000 -mgain 0.9 -auto-threshold 3`, plus `-fit-spectral-pol 4` in
    B) and `-apply-primary-beam`. α by rang's fit (`alpha_pb`, snr 10, limit
    0.005) over WSClean's apparent channel images, with WSClean's own beam as
    `-NNNN-pb.fits` (the beam it divided by: WSClean's `-image` over its
    `-image-pb`, checked against its `-beam-0.fits`).
  - **Wk (attribution):** WSClean's apparent channel images with rang's
    katbeam correction (`pb_images` katbeam 0.005, `alpha_pb` snr 10).
- **Read:** as section 3's `read`, at each source's restored MFS peak; and
  per source and channel the beam ratio katbeam / WSClean, whose weighted
  slope against ln ν is the α offset the beam models alone predict.
- **Tolerance:** section 3's P1 numbers, applied to the difference W - G on
  the gated set (beam at the top channel ≥ 0.1): every |α_W - α_G| ≤ 0.1 and
  the median ≤ 0.05, per imaging arm over the three seeds.
- **Attribution of a miss:** to the beam model when Wk - G meets the same
  tolerance and W - G is within 0.02 of the beam-ratio prediction at every
  gated source; to the imager when Wk - G misses. Anything else is reported
  as not attributed.
- No change to rang follows from this read alone: the option stays off by
  default and the beam model is section 4's open item.

## 7. The WSClean read: results (2026-12-16, glacier, shared holds; post hoc to sections 1-4)

**Not met by section 6's rule; attributed to the beam model.** Archive
[results/host-185-167/w167/](results/host-185-167/w167/) (`w167.json` per
source, `score.json` for arm G); scripts `w167.sh` (arm W) and
`w167_read.py` (Wb, Wk, the prediction and the verdict) in
[results/host-185-167/](results/host-185-167/). Runs in
`D:\rang\outputs\20261216-host167`.

| imaging arm | gated | max abs(α_W - α_G) | median | max abs(α_Wk - α_G) | median | max abs(W - G - prediction) |
| --- | --- | --- | --- | --- | --- | --- |
| A | 24 | 0.318 | 0.127 | 2.4e-5 | 1.0e-5 | 2.4e-5 |
| B | 24 | 0.317 | 0.127 | 1.9e-5 | 6.3e-6 | 1.9e-5 |

- **Arm G on the host reproduces section 5**: max abs(α_pb - α) 0.0017
  (A) and 0.0015 (B), medians 0.0005, P1 and P2 pass.
- **The imagers agree**: WSClean's apparent channel images corrected with
  katbeam (Wk) give gemclean's α to 2.4e-5 at every gated source.
- **The beams do not.** WSClean divides by its `-beam-0.fits` (image /
  image-pb over beam-0 has median 1.0000000000 in every channel). EveryBeam
  0.9.1 picks its beam by `TELESCOPE_NAME` (MeerKAT here; an unknown name is
  refused, "telescope type ... is not implemented"), and it does not read
  `DISH_DIAMETER`: 13.5 m and 25 m give the same beam-0 (checked on a copy of
  seed 167, `ebtest`). Which MeerKAT response v0.9.1 implements was not read
  from its source. Its half-power radius is 0.711 deg at 909.5 MHz and
  0.391 deg at 1658.5 MHz, close to a uniformly illuminated 13.5 m aperture
  (0.72 and 0.395 deg), and it goes negative near 0.8 deg at the top
  channel. It is narrower than katbeam's azimuthal average, more so at the
  top of the band: katbeam / EveryBeam at 0.4 deg is 1.057 at 909 MHz and
  1.215 at 1659 MHz, at 0.6 deg 1.134 and 1.488. W - G grows with radius
  (median per radius 0.011 at 0.1 deg, 0.045 at 0.2, 0.10 at 0.3, 0.16 at
  0.4, 0.22 at 0.5, 0.29 at 0.6, 0.27 at 0.7) and equals the α offset the two
  beams alone predict to 2.4e-5.
- So this read cannot tell which beam is right: the sky was attenuated with
  katbeam, so G is right by construction. Which model fits the real MeerKAT
  beam is section 4's open item (holography or the Mauch et al. 2020 model
  against both). Nothing in rang's fit or masks is implicated.
- WSClean (`-j 4`, shared 4-slot holds) took 22-26 s per image against
  gemclean's 48-177 s in this host's runs (lock waits included for gemclean;
  not a timing comparison).

## 8. The beam against holography (rule written 2026-12-16, before the holography read)

Post hoc to sections 1-4; diagnostic, no change to rang. Section 7 left open
which beam fits MeerKAT. This read measures the half-power width of the
de Villiers (2023) L-band holography array average (DOI 10.48479/wdb0-h061,
CC BY-NC 4.0; the B1-0 product, `beam-model-61.md` section 1) and of the two
models, and the α error each model implies. Script and compact archive:
[results/holo-167/](results/holo-167/) (widths and errors only, no maps).

Known before this rule: EveryBeam 0.9.1's half-power radius (0.391 deg at
1658.5 MHz, section 7) and its source (`circularsymmetric/meerkatcoefficients.h`,
`voltagepattern.cc`, tag v0.9.1, `dd80f46b`), which already suggests the
cause below. The holography has not been read at these frequencies in this
work.

- **Frequencies:** the eight channel centres of section 3 (909.5, 1016.5, ...,
  1658.5 MHz), which are holography channels 64, 192, ..., 960 exactly. 1658.5
  MHz is above the paper's usable range (channels 0-899) and above katbeam's
  table (it holds 1650 MHz there, section 2 of `mosaic.py`'s docstring); so
  1284 MHz (channel 512) and 1605.0 MHz (channel 896) are also reported, and
  channel 960's smoothness is checked against channels 900-1023 (FWHM × ν
  and `beam_compact.channel_noise`).
- **Quantities:** holography Stokes I = ½ Σ |J|² over the four Jones terms,
  HH = |J_HH|², VV = |J_VV|², each divided by its value at (0, 0)
  (`beam_compact.load_average` convention, x = margin[col], y = margin[row]).
  katbeam 0.1 `JimBeam('MKAT-AA-L-JIM-2020')` `I`, `HH`, `VV` (|·|²) with
  the same x, y. EveryBeam 0.9.1: rang's own evaluation of the code path
  read above (no EveryBeam code copied), checked against WSClean's
  `-beam-0.fits` from section 7 at all eight channels.
- **Method:** the map on its 128² grid at 0.0625 deg is interpolated with a
  bicubic spline; along each line through (0, 0) at position angles 0, 15,
  ..., 165 deg the two half-power crossings are found by root finding and
  the cut FWHM is their separation. The azimuthal FWHM is twice the
  half-power radius of the profile averaged over 360 angles. Centre: (0, 0),
  the pointing centre (squint shows as unequal half-widths, reported). The
  method floor: katbeam sampled on the same grid and run through the same
  code, against katbeam evaluated directly.
- **α error:** per radius 0.1-0.7 deg (section 3's gated set) and position
  angle, the weighted slope against ln ν of −ln(B_model / B_holo) over the
  eight channels, weights (B_holo (ν/ν0)^−0.7)² (section 2's (S/σ)² with
  equal σ), ν0 = 1284 MHz: the α offset a source there gets when the model
  corrects a sky seen through the holography beam. Reported as the median
  and range over position angle; models are azimuthally symmetric.
- **Tolerance (frozen here):** a model matches the holography when its
  azimuthal-average Stokes I FWHM is within 2 % of the holography's at
  1658.5 MHz, 1605.0 MHz and 1284 MHz, and its median α error is at most 0.05
  (section 3's median tolerance) at every radius up to 0.7 deg.
- **Cause:** a mismatch is attributed only when rang's evaluation of the
  model's code reproduces its output, and the cause is a named parameter
  of that code.
