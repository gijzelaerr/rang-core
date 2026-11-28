# Gate 3c: why channel averaging loses flux with radius, and what the unaveraged 1.31 % is

Issue #7, gate 3c on E2-N. Branch `gate3c-averaging`. Proposal frozen on 2026-11-28 before any
code that tests it and before any prediction below was computed. Follows
[gate3c-rerun.md](gate3c-rerun.md) section 7. No frozen verdict is rescored here: gate 3c on E2-N
stays not met as frozen, whatever this note finds.

## 0. What was seen before this note was written

These numbers come from the archived scores (`results/gate3c-compact-avg/g3c-n.json` for arm A,
`g3c-d.json` for arm U, `results/gate3c-rerun/e2n/g3c-n.json` for 6.2). They were computed on
2026-11-28 before this note was written, so they are **seen**, and nothing below is frozen on them.

- **U against WSClean (W2), inner 0.7°, by WSClean SNR.** Scatter 2.72 % at 10-15σ (n 124), 1.60 %
  at 15-25σ, 0.79 % at 25-50σ, 0.34 % at 50-200σ and 0.08 % above 200σ. Scatter × SNR is flat at
  0.26-0.31. The per-source difference U − W2 has a robust spread of 0.25-0.42σ in every SNR bin,
  with its median within 0.05σ of zero, where σ is WSClean's MFS residual MAD and the flux is the
  8-channel sum divided by 8. So the 1.31 % is an additive per-source term, not a flux-scale term.
- **WSClean against itself.** 6.2's GeMClean A and 7.1's GeMClean A are the same image (the logs
  match to every digit), so per source ratio(6.2) / ratio(7.1) = W2 / W1. Matched over 309
  sources, it reads median 0.9996 and scatter **0.66 %**, with 1.44 % at 10-15σ, 0.77 %, 0.37 %,
  0.11 % and 0.04 %. Scatter × SNR is 0.09-0.17.
- **A against WSClean, per output channel.** The medians run 1.0097 to 0.9852. The radial medians
  are as in 7.1.

The GeMClean-versus-WSClean term is therefore about twice WSClean's own run-to-run play,
1.13 % in quadrature above it. Both terms scale as 1/SNR.

## 1. Hypotheses

- **HA (averaging).** Arm A's radial loss is the decorrelation of averaging n native channels
  into one labelled with the group's unweighted mean frequency, as `spectral::average_channels`
  does. For a point source at direction (l, m), the averaged visibility of a row is the true one
  times F = (1/n_u) Σ_k exp(2πi τ (ν_k − ν̄)/c), summed over the group's unflagged channels k. Here
  τ = u l + v m + w (√(1 − l² − m²) − 1) in metres and ν̄ is the group's mean frequency. With full
  groups F = D_n(x) = sin(nπx) / (n sin πx), where x = τ δν / c and δν is the native channel width.
  The fitted peak at the source is therefore Σ w Re F / Σ w, taken over the imaging weights w.
  Nothing else (time smearing, native-channel smearing, the w-term, the gridder) differs between
  A and U.
- **HB (the unaveraged 1.31 %).** The residual scatter is additive disagreement between two
  deconvolutions of the same data. It is not a GeMClean flux, beam or gridding error. Part of it
  is WSClean's own run-to-run play (0.66 %, section 0). What is not claimed: that GeMClean's
  deconvolution equals WSClean's; that the 1.13 % quadrature excess is noise.

## 2. Measurements

### P1. E2-N: the averaging prediction against the archived A/U (measurement seen, prediction not)

- **Data.** E2-N `e2n.ms` on nash (field 3, ASKAPJ1745, cross-correlations): UVW, CHAN_FREQ,
  CHAN_WIDTH, the phase centre, and FLAG as after apply. The FLAG is the saved version
  `flags.rang_selfcal_20261117T072854Z`, which R1 showed equals FLAG after apply. A niced read-only
  extraction on nash (`nice -n 19 ionice -c3`) writes these to an `.npz`. It is copied to
  `D:/rang/outputs/20261128-gate3c-averaging/`, and nothing in E2-N's root is written. No imaging
  or calibration runs on nash.
- **Measured (seen).** Per source in `g3c-d.json`, m = Σ_c A_c / Σ_c U_c, using the 8 per-channel
  GeMClean fits of arm A (`g3c-n.json`) and arm U, matched by pixel. WSClean cancels.
- **Predicted (new).**
  - Imaging weights are WSClean's Briggs 0.5 with MF weighting, from `rang.core_weights.imaging_weights`
    on A's averaged visibilities. The geometry is GeMClean's: padded 6144² grid at 2″, rank filter
    (3, 16), and data weight 1 per unflagged Stokes I native sample, summed in a group. Stokes I is
    flagged where XX or YY is flagged.
  - Per output channel c, p_c = Σ w Re F / Σ w over the rows and groups of that channel. The direction
    (l, m) is the source's pixel on the SIN grid: l = −(x − N/2)·2″, m = (y − N/2)·2″.
  - The prediction is then p = Σ_c p_c U_c / Σ_c U_c.
  - A natural-weight variant is reported, not gated.
- **Tolerance (frozen).** In each of the scorer's five radial bins (0-0.35°, 0.35-0.7°, 0.7-1.0°,
  1.0-1.4°, 1.4-2.5°), |median(m) − median(p)| ≤ 0.005. Reported, not gated: for sources ≥ 50σ, the
  median and robust scatter of m − p.
- **Reading.**
  - **Explained:** every bin meets the tolerance.
  - **Partly explained:** a bin misses, but in the 1.4-2.5° bin the predicted loss 1 − median(p) is
    at least half the measured loss 1 − median(m). Then the partial-flag term, the fixed-beam fit and
    the restoring-beam difference are examined and named, post hoc.
  - **Not explained:** otherwise.

### P2. GeMClean's own predictor against GeMClean's own dirty images (unseen, synthetic)

- **Code under test.** GeMClean computes HA's prediction from its own imaging weights, for full
  groups D_n(x). It averages over 16 directions at azimuths 2πk/16, at radii of 0.25, 0.5, 0.75
  and 1.0 times the image half-width, and at the half-diagonal. It prints the loss 1 − p, and
  writes it to `-report.json` (`averaging`) whenever `-average-channels` > 1.
- **Data.** `examples/gemclean_bench_simulate.py`, noiseless (`--noise-ujy 0`): 64 MeerKAT dishes,
  2 h at 16 s, E2-N's declination, 32 channels of E2-N's native width from 1,284 MHz. The sky is
  1 Jy points at the 16 predictor azimuths and the 5 predictor radii (80 points) on pixel centres,
  for a 6144² × 2″ image.
- **Arms.** GeMClean dirty (`-niter 0`), Briggs 0.5, `-channels-out 8 -join-channels`,
  `-average-channels` 1, 2 and 4.
- **Measure.** At each radius, the mean over the 16 points of (MFS dirty pixel averaged / MFS dirty
  pixel unaveraged) at the true pixel, against GeMClean's printed p at that radius.
- **Tolerance (frozen).** |measured − p| ≤ 2e-3 at every radius, for n = 2 and n = 4. The
  allowance covers sidelobes of the other points, whose own decorrelation differs at other radii.
- **Reading.** Met: the predictor is validated. Missed: the predictor ships only as a labelled
  estimate, and the miss is reported.

### P3. The 1.31 %: each imager against a known truth (unseen, synthetic)

- **Data.** The same simulator with noise:
  - 64 dishes, 2 h at 16 s, E2-N's declination;
  - 64 channels across 856-1,712 MHz, so no averaging and no intra-channel smearing in either
    imager;
  - a flat-spectrum sky of point sources from a power law dN/dS ∝ S^−1.7 between 8σ and 1,000σ of
    the image noise, uniform over the image, drawn so that about 300 fall within 0.7° at ≥ 10σ;
  - 4 Gaussians of FWHM 30-120″ at 20-50σ peak, so that multiscale has work.
  - Seeds: sky 20261281, noise 20261282. The noise is set so that WSClean's MFS residual MAD is
    close to E2-N's (1.7e-5 Jy).
- **Image.** 3072² × 2″ (half-width 0.85°, so it holds every inner-0.7° source). Settings are E2-N's
  image stage otherwise: Briggs 0.5, `-channels-out 8 -join-channels -fit-spectral-pol 2`,
  `-multiscale`, `-auto-mask 5 -auto-threshold 3 -mgain 0.9 -niter 1000000`, `-wgridder-accuracy
  1e-4` and unit weights. WSClean also takes `-no-min-grid-resolution`.
- **Arms.**
  - G: GeMClean, 8 threads.
  - W1 and W2: WSClean 3.7 run twice, identically, at `-j 8`.
  - G-deep and W-deep: the same, with `-auto-threshold 1 -auto-mask 3`.
- **Measure.**
  - Candidates and per-source fluxes come from `e2_score3c_a.py`'s own functions, unchanged: the
    fixed-beam fit per channel, summed over the 8 channels.
  - Truth T is **noise-matched**, so that the noise both imagers share cancels in X/T. Per channel,
    T = S + the fixed-beam fit at the source on GeMClean's dirty image (`-niter 0`, same weighting
    and channels) of a noise-only twin MS. The twin has the same noise seed and no sky; the
    simulator gives the same noise for every sky. T is summed over the 8 channels, for points
    ≥ 10σ that are isolated by the scorer's rule. The Gaussians are excluded from the ratios.
  - Robust scatters of G/T, W1/T, W1/W2 and G/W1 are reported inner 0.7°, by SNR bin.
- **Reading (frozen).** Let s(X) be the inner-0.7° robust scatter.
  - **HB holds, equal imagers:** s(G/T) ≤ 1.2 s(W1/T). The G/W scatter is then two deconvolution
    errors of comparable size, and gate 3c's 1 % is a bound on agreement between two imagers, which
    neither can be held to alone. Outcome "null: additive deconvolution disagreement, not a rang
    defect".
  - **GeMClean worse:** s(G/T) > 1.2 s(W1/T). Then if G-deep brings s(G-deep/T) to ≤ 1.2
    s(W-deep/T), the cause is named as depth. Otherwise the defect is GeMClean's and is not
    attributed further here.
  - **GeMClean better:** s(G/T) < s(W1/T) / 1.2. The excess is WSClean's.
  - **Reported, not gated:** s(G/W1) beside s(W1/W2). If s(G/W1) ≤ 1.5 s(W1/W2) in the
    simulation, while E2-N shows about 2×, the E2-N excess is a feature of the real data that the
    simulation does not reproduce, such as extended emission or the 1,000,000-component cap that
    both E2-N arms hit. It is then not attributed.

## 3. The fix and its decision rule

- **The default is already `average_channels: 1`** (`core_config.py`). E2-N set 2 and E2-A set 8
  explicitly, so the radial loss is a choice made in the configuration, not a default.
- **What is built.**
  - (i) P2's predicted loss is printed and reported.
  - (ii) A warning is printed when the loss at the image half-width is above 1 %.
  - (iii) An opt-in `-average-channels-max-loss <f>` (rang: `image.average_channels_max_loss`,
    default null) picks the largest factor ≤ the requested one whose predicted loss at the
    half-width is ≤ f, using the natural (data) weights before averaging, and prints the choice.
  - Behaviour is unchanged when the option is unset: images byte-identical. Changing the default is
    left to the owner.
- **Not built, and the rule that would change that.** Baseline-dependent averaging (BDA) and an
  averaging-aware forward operator are not built. Their best case is the saving that averaging
  gives at all.
  - On E2-N, measured in 7.1, that saving is wall 56,353 → 50,547 s (1.11×) and peak RSS 72.4 →
    61.3 GB (−15 %). The dirty pair gives 2,273 → 2,132 s.
  - From E2-N's UVW, P1 also reports the fraction of visibilities that n = 2 could average at ≤ 1 %
    loss at the 1.7° half-width. BDA is recommended for a follow-up only if that fraction would save
    ≥ 25 % of visibility memory on E2-N, or on a 4,096-channel set by the same formula.
  - An averaging-aware degridder needs every native channel's phase on the forward and adjoint
    passes, so it keeps the gridding cost and saves only visibility memory. It is not pursued.
- **Byte identity.** Main's GeMClean and the branch's give byte-identical FITS with the option
  unset, on a small simulated case with `-average-channels` 1 and 2. This is checked before merge.

## 4. Cost and host

All runs are on glacier through `heavy_lock.py`, at ≤ 8 slots / 24 GB. WSClean runs in WSL Docker
(`rang-wsclean-native:3.7`), with scratch on WSL's own disk. Wall times and peak RSS go to
`tool-timings.md`. If P3's memory does not fit 24 GB at 3072², the image becomes 2560² × 2″
(half-width 0.71°), labelled.

## 5. Measured result

All on glacier unless named. Run root `D:/rang/outputs/20261128-gate3c-averaging`; archive
[results/gate3c-averaging/](results/gate3c-averaging/).

### 5.1 P1: E2-N, dirty-peak prediction against the archived A/U (measurement seen)

E2-N field 3 extraction: 1,596,004 rows, 1,024 channels of 835,937.5 Hz, 64.9 % of XX samples
flagged after apply. It ran read-only on nash at nice 19 / ionice -c3, taking 60 s and 2.2 GB RSS.
Copied to D: in 44 s (487 MB). P1 itself took 131 s at 2 slots.

| Bin (°) | n | measured A/U | predicted (Briggs) | predicted (natural) | met (±0.005) |
| --- | ---: | ---: | ---: | ---: | --- |
| 0-0.35 | 118 | 1.0046 | 0.9979 | 0.9984 | no |
| 0.35-0.7 | 186 | 0.9931 | 0.9897 | 0.9924 | yes |
| 0.7-1.0 | 120 | 0.9841 | 0.9750 | 0.9820 | no |
| 1.0-1.4 | 71 | 0.9711 | 0.9328 | 0.9517 | no |
| 1.4-2.5 | 25 | 0.9468 | 0.8868 | 0.9208 | no |

- **Reading: partly explained** (frozen rule). The predicted loss exceeds half the measured loss,
  but it is in fact about twice the measured loss.
- Per channel the measured loss is 0.25-0.6 of the predicted loss in every bin beyond 0.7°.
- At ≥ 50σ, m − p has median +0.64 % and scatter 0.75 % (n 92).
- Inside 0.35° the measured A/U is above 1. A's channel 0 reads 1.033 there, where the
  decorrelation is negligible. This is the depth difference between A (6 major cycles, stopped on
  Threshold) and U (5, stopped on the component cap), and it is not averaging.

### 5.2 P1′ (A1, post hoc): restored-beam predictor against the same A/U

Also **partly explained**: 1.4-2.5° predicted 0.883, 1.0-1.4° 0.924. The predictor over-predicts
as P1 did. It is not the explanation (`p1r.json`).

### 5.3 P2: GeMClean's predictor against its own dirty images (unseen): **met**

Noiseless ring sky, 64 points, 6144² × 2″, 907,200 rows × 32 channels of E2-N's width, dec −50.86°.
Measured is the mean over 16 azimuths of the dirty pixel ratio. Predicted is GeMClean's own printed
imaging-weight figure.

| Ring | n = 2 measured | n = 2 predicted | n = 4 measured | n = 4 predicted |
| --- | ---: | ---: | ---: | ---: |
| 0.427° | 0.99281 | 0.99285 | 0.96562 | 0.96560 |
| 0.853° | 0.97185 | 0.97177 | 0.87601 | 0.87543 |
| 1.280° | 0.93773 | 0.93779 | 0.75984 | 0.76010 |
| 1.706° | 0.89256 | 0.89256 | 0.64986 | 0.65013 |

- Largest |Δ| is 6e-4 (tolerance 2e-3).
- **The averaging loss in the dirty image is exactly HA's decorrelation:** sin(nπx)/(n sin πx) over
  the imaging weights, with nothing else.
- Each dirty run took 301-313 s at 8 threads with a peak of 32.5 GB. That is above this task's
  booking of 22 GB; the 6144² dirty pass needs it.

### 5.4 P2b (A1): noiseless clean, restored fluxes (unseen): **not met**

3072² × 2″, n = 2 against n = 1, fixed-beam fluxes summed over 8 channels:

| Ring | measured | p′ (restored) | p (dirty) |
| --- | ---: | ---: | ---: |
| 0.213° | 0.99939 | 0.99870 | 0.99816 |
| 0.427° | 0.99756 | 0.99479 | 0.99266 |
| 0.640° | 0.99446 | 0.98833 | 0.98357 |
| 0.853° | 0.99025 | 0.97936 | 0.97101 |

- The deconvolution recovers about two thirds of the dirty-peak loss: the measured restored loss is
  0.34-0.38 of p's. On E2-N it was 0.25-0.6 (5.1).
- Neither closed form predicts restored fluxes. The amount recovered depends on the clean: the
  averaged arm needed 200,000 components and 4 major cycles, the unaveraged one 5,639 and 5.
- **What ships:** GeMClean reports the dirty-peak loss, validated in P2, as an **upper bound** on
  the restored-flux loss, and says so. The restored predictor of A1 is removed from the code. The
  guard (`-average-channels-max-loss`) uses the natural-weight dirty-peak loss, which is
  conservative.
- Timings: clean n = 1 128 s (15.3 GB), n = 2 556 s (16.2 GB), 8 threads.

### 5.5 Why the averaged path loses flux with radius (answer)

- `-average-channels n` averages n native channels into one labelled with their mean frequency.
- A source at offset (l, m) then has each visibility multiplied by D_n(x) = sin(nπx)/(n sin πx),
  where x = (u l + v m + w(n−1)) δν / c. For n = 2 this is cos(πx), and it holds even for a group
  with one flagged channel, since the phase is ±πx either way.
- The dirty peak is the imaging-weight mean of D_n. That is exact to 6e-4 (P2). For E2-N's 2″ grid
  it predicts a loss of 11 % at the 1.7° half-width (Briggs 0.5).
- CLEAN with major cycles recovers a part of it that depends on the clean. E2-N's restored fluxes
  lose about half the dirty figure: 5.3 % at 1.4-2.5°, 2.9 % at 1.0-1.4°.
- The loss grows as r² and does not depend on frequency, because x is in metres.
- WSClean has no averaging, so the gate sees all of it.
- BDA bound (section 3), from E2-N's UVW: at ≤ 1 % loss at 1.7°, only 16 % of the visibilities
  could be averaged by 2, saving 8 % of visibility memory. On a 4,096-channel set by 8, 14 % could
  be, saving 13 %. Both are below the 25 % bar, so **BDA is not recommended.**

## A1. Amendment, 2026-11-28 (post hoc: written after P1 was read)

P1 read **partly explained** under the frozen rule: the predicted loss is at least half the measured
loss in the outer bin. In fact the prediction is twice the measured loss: 1.4-2.5° measured 0.947,
predicted 0.887 (section 5). Reading why, before computing anything new: P1 predicts the **dirty**
peak, which weighs every sampled baseline by its imaging weight. The scorer fits the **restored**
image, which is model ⊗ restoring beam + residual. When the deconvolution has fitted the smeared
data, the model's visibilities follow the decorrelated data. The restored peak is then the
decorrelation weighted by the restoring beam's Fourier transform, a Gaussian in uv. That Gaussian
weighs the long baselines, which decorrelate most, far less than Briggs 0.5 does.

- **HA′ (post hoc).** For a restoring beam with image-plane covariance Σ, the restored peak of an
  averaged point source at (l, m) in an output channel of central frequency ν is
  p′ = exp(−½ aᵀ Σ⁻¹ a / (2π)²), with a = π (δν / ν)(l, m). This is the Gaussian average of
  cos(π x) for n = 2. For general n it is the second-order term (n² − 1)/3 × (π δν/ν)² in place of
  π² (δν/ν)², which this note uses for n > 2.
- **P1′ (post hoc, seen measurement).** As P1, but p′ per channel. It uses WSClean's fitted beam for
  that channel from the archived `ws-n-clean.out` (GeMClean fits its own PSF on the same weights).
  The tolerance, bins and reading are P1's. It is labelled post hoc, because the measurement it is
  read against has been seen.
- **P2b (post hoc in design, unseen data).** P2's simulated MS, cleaned noiselessly with
  `-average-channels` 1 and 2. Settings are E2-N's clean settings, but with `-auto-threshold`
  replaced by `-threshold 1e-4` Jy and `-niter 200000`, since a noiseless residual has no
  noise-based threshold.
  - Measure: at each radius, the mean over the 16 points of the ratio of the fixed-beam fluxes
    (`e2_score3c_a.py`'s fit), summed over channels, against GeMClean's printed p′ at that radius.
  - Tolerance: |measured − p′| ≤ 3e-3 for n = 2 at every radius. Also reported: the same against p.
- **Code.** GeMClean also reports p′ (`averaging.restored_loss`), per radius, from its own fitted
  restoring beams after the PSF fit. The guard (`-average-channels-max-loss`) stays on the natural
  dirty-peak loss, which is the larger, conservative figure, because the restoring beam is not
  known before averaging.

## A2. Amendment, 2026-11-28: P2 and P2b geometry, before either ran (design; nothing new seen)

- **P2 point positions.** The half-diagonal radius (√2 × half-width) lies outside a square image at
  most azimuths, and the half-width itself is the edge pixel at azimuths 0, 90, 180 and 270°.
  - P2 therefore places its 16-azimuth rings at 0.25, 0.5 and 0.75 × the half-width, and at the
    half-width less 4″, which moves the predicted loss there by about 0.5 % of itself.
  - The half-diagonal is reported only as GeMClean's printed figure, not measured.
  - That gives 64 points, each the nearest pixel centre to its (r, φ).
- **P2b image.** GeMClean's 8-channel multiscale clean at 6144² held 61-72 GB on E2-N, above this
  task's 24 GB.
  - P2b images 3072² × 2″ (half-width 0.853°), so its predictor radii are 0.21, 0.43, 0.64 and
    0.85°.
  - It uses its own simulated MS: P2's array, channels and noiseless set-up, with the same four rings
    scaled to the 3072² half-width.
  - Its tolerance stays 3e-3.
- **P3 noise and sky.** `--noise-ujy 12` (natural weighting) is aimed at Briggs 0.5 residual MAD near
  E2-N's 17 µJy. Fluxes are drawn in units of σ_ref = 17 µJy. The scorer's own σ (WSClean's MFS
  residual MAD) sets the SNR bins. 760 points are drawn uniformly over the 3072² image (expected
  about 300 isolated ≥ 10σ within 0.7°), plus 4 Gaussians. Seeds as frozen (sky 20261281,
  noise 20261282).

## A3. Amendment, 2026-11-28 (post hoc: after P3's first scoring was read)

P3's first scoring gave every arm about 18 % scatter against the noise-matched truth. The noise
term was uncorrelated with the arms' errors (r = 0.04) and had a robust spread of 5σ, against 1σ
for G − S. The cause is a measurement fault: the free-centre fixed-beam fit (`flux_at`) on the
noise-only twin image wanders off the source and returns nonsense amplitudes, up to 0.28 Jy.

- **Fix (A3).** The twin's term is the beam-fixed Gaussian's amplitude at the true position, by
  linear least squares on the same 9 × 9 cut (`noise_at`). The arms keep `flux_at`, as the gate's
  scorer does.
- **Reading.** The frozen P3 rule is read on the rescored numbers. The first scoring is kept as
  `p3-score-v0.json`. Its reading (equal imagers) is not used, since its truth was broken.

### 5.6 P3: each imager against a noise-matched truth (unseen data; read after A3)

Simulated sky: 764 components (760 points, 4 Gaussians), 64 dishes, 2 h, 64 channels over
856-1,712 MHz, dec −50.86°. Imaged at 3072² × 2″ with E2-N's settings and no averaging.
σ = 14.1 µJy (W1's MFS residual MAD). 282 isolated points ≥ 10σ within 0.7°.

| Pair | median | robust scatter | 10-15σ | 15-25σ | 25-50σ | 50-200σ | > 200σ |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| W1 / truth | 0.9958 | 0.88 % | 1.93 | 1.07 | 0.53 | 0.56 | 0.08 |
| G / truth | 0.9955 | 0.97 % | 1.97 | 1.18 | 0.68 | 0.55 | 0.10 |
| W1 / W2 | 1.0000 | 0.00 % | – | – | – | – | – |
| **G / W1** (as the gate) | 1.0001 | **0.16 %** | 0.18 | 0.14 | 0.44 | 0.06 | 0.01 |
| Gdeep / Wdeep | 1.0000 | 0.18 % | 0.31 | 0.20 | 0.38 | 0.07 | 0.02 |
| G / Wdeep (depths differ) | 0.9888 | **0.96 %** | 1.18 | 0.85 | 0.58 | 0.61 | 0.07 |
| G / Gdeep (same imager) | 0.9886 | 0.91 % | 1.19 | 0.70 | 0.56 | 0.55 | 0.06 |

- **Reading (frozen rule, on the A3 rescoring): HB holds, equal imagers.** s(G/T) / s(W1/T) =
  1.10, within 1.2. Outcome: **null; the additive term is deconvolution disagreement, not a rang
  defect.**
- With matched settings, GeMClean and WSClean agree at 0.16 %. Both stop on threshold after 4 major
  cycles, with 26,324 and 25,918 components. That is six times inside 3c's 1 %. W1 and W2
  give identical fitted fluxes; the FITS were not compared with `cmp`.
- **Depth moves the row more than the imager does.** Changing only one arm's depth (3σ/5σ against
  1σ/3σ) gives 0.91-0.96 % scatter, whichever imager is the deeper one.
- Two points weigh against depth being E2-N's term:
  - It shifts the median by 1.1 %, where E2-N's median is 1.0001.
  - Its scatter × SNR is not flat (1.18, 0.85, 0.58, 0.61 % by bin), where E2-N's is flat at
    about 0.3.
- On E2-N both arms stopped on the 1,000,000-component cap: U after 5 major cycles, and WSClean at
  3.22 Jy. Their depths were therefore not matched, and WSClean's own run-to-run play there was
  0.66 %. At matched depth the simulation does not reproduce E2-N's 1.31 %. By the frozen rule,
  E2-N's excess is therefore **not attributed**. A depth mismatch from the cap is a hypothesis
  (tested in A4). Extended emission and direction-dependent effects, which the simulation lacks,
  are others.
- Timings (glacier, 8 threads):
  - GeMClean: twin dirty 55 s, G 456 s (17.5 GB peak), Gdeep 614 s (17.5 GB).
  - WSClean 3.7 `-j 8`: W1 716 s, W2 691 s, Wdeep 1,085 s.
  - Scoring: 32 s.

### 5.7 Verdicts and what changes

- **Averaging (HA): explained by the dirty predictor.** P2 is met to 6e-4. The restored loss is a
  deconvolution-dependent fraction of it: 0.34-0.38 in P2b, 0.25-0.6 on E2-N. P1 reads "partly
  explained" because its target was the restored loss.
- **Fix:**
  - GeMClean prints and reports the dirty-peak loss (`averaging` in `-report.json`), and warns
    above 1 % at the half-width.
  - E2-N's config would have warned. From E2-N's own UVW and FLAG (`e2n-halfwidth.json`), n = 2
    at the 1.707° half-width loses 8.1 % with natural weights (the guard's figure) and 11.7 % with
    Briggs 0.5.
  - Opt-in `-average-channels-max-loss` / `image.average_channels_max_loss`.
    - With 0.01, E2-N steps from 2 to 1.
    - A 4,096-channel set has no E2-A UVW computed here. Using E2-N's geometry with a quarter of
      its width as a proxy, n = 8 loses 9.9 % and n = 2 0.53 %, so the guard would step 8 to 2,
      not to 1.
    - Exercised on a synthetic MS: requested 4 at 0.01 gives 1, and at 0.02 gives 2. At 0.02 the
      45 FITS are byte-identical to a plain `-average-channels 2` run.
  - Defaults are unchanged: `average_channels` is already 1. The guard's default (null) is left to
    the owner.
  - Cost of not averaging on E2-N (7.1): wall 1.11× (50,547 → 56,353 s) and peak RSS +11 GB
    (61.3 → 72.4 GB). BDA would save at most 8-13 % of visibility memory (5.5), so it is not built.
- **The unaveraged 1.31 % (HB): null in simulation.** GeMClean and WSClean agree to 0.16 % at
  matched depth, and either imager moves by about 0.9 % with depth alone. E2-N's excess is not
  reproduced and not attributed; see A4 for the cap.
  - Recommended E2-N rerun, not run here because the data and tables exist only as a 14-17 h
    nash job: both arms unaveraged with a component cap that does not bind (`-niter` 10,000,000),
    or both stopped on the same threshold, with WSClean run twice.
  - Prediction for that rerun: scatter ≤ 1 %.
- **No frozen verdict changes.** Gate 3c on E2-N stays not met.

### 5.8 Byte identity (section 3)

- **Setup.** Main checkout's installed gemclean against the branch's, option unset, on P2b's MS:
  1024² × 2″, 4 joined channels, 2,000 iterations, `-average-channels` 1 and 2.
- **Result.** All 50 FITS are byte-identical (`cmp`). Main's extension was built from main at an
  unrecorded commit before `31a97557`. The only additions are the printed lines and
  the report's `averaging` key.

## A4. Amendment, 2026-11-28 (post hoc: after P3 was read)

P3 does not reproduce E2-N's 1.31 % at matched depth. On E2-N both arms stopped on the
1,000,000-component cap. A4 tests that directly on P3's MS: GeMClean and WSClean with
`-niter 13000` and otherwise G's and W1's settings. 13,000 is about half of the 26,324 and 25,918
components G and W1 needed, so the cap binds in both. The arms are labelled Gcap and Wcap.

- **Reading.** If s(Gcap/Wcap) ≥ 0.7 % (half of E2-N's 1.31 % or more), a binding cap is named as
  sufficient to produce an E2-N-sized term. If it is below 0.35 %, the cap is not that cause in
  this simulation. In between, the result is inconclusive.
- **Stated beforehand.** The median shift with depth in P3 was 1.1 %, but E2-N's median is 1.0001,
  and that weighs against depth.

### A4 result

- **Arms.** Gcap stopped on Components: 13,000 components, 2 major cycles, 240 s. Wcap stopped on
  the iteration limit after 3 major cycles, 430 s.
- **Result.** **s(Gcap/Wcap) = 0.17 %**, median 0.9997. By bin: 0.14, 0.15, 0.47, 0.07 and 0.01 %.
  Both capped arms lose about 3.4 % of the flux against the full cleans (W1/Wcap median 1.031,
  scatter 2.3 %), and they lose it equally.
- **Reading (A4 rule): below 0.35 %, so a cap binding equally in both imagers is not the cause in
  this simulation.**
- **What stands.** E2-N's 1.31 % remains not attributed. The candidates left are those the
  simulation lacks: extended emission, direction-dependent effects, real flags and weights. Also
  left is a cap that binds at *different* depths: on E2-N, U and WSClean stopped at different
  points.
- Score `p3-score-a4.json`.
