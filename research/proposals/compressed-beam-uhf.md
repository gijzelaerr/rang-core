# Proposal: a compact frequency-transformed beam model for MeerKAT UHF

Status: **proposed, 2026-11-25 (digest [2026-11-25](../digests/2026-11-25.md), rank 1;
issue [#61](https://github.com/gijzelaerr/rang-core/issues/61), now v0.6.0);
DRAFT protocol added 2026-12-05 (last section), superseded the same day by
the frozen protocol in [beam-model-61.md](../beam-model-61.md); measured
2026-12-05: stage 0 failed, UHF PARTIAL (0.31 × JimBeam-UHF's held-out MSD,
bar 0.25; never better than interpolating the cube).
Nothing built or measured. A storage and accuracy claim for a beam model;
no calibration claim. Beam and pointing calibration (B1-3) stays closed.**

## Hypothesis

A MeerKAT UHF primary-beam model made of one base pattern per antenna (or
array average) under frequency-dependent scaling and shifting, fitted to the
de Villiers (2023) UHF holography, reproduces the holography on held-out
channels to within the holography's own noise (χ²/dof ≤ 1.2), at ≥ 100:1
compression against the 34.9 GB cube, so that #11 (UHF) gets a beam model
without shipping or streaming the cube.

Source: Pashapour-Ahmadabadi et al. 2026, a NIFTy generative beam on the
L-band array-averaged Stokes I holography: χ²/dof ≈ 1, 400:1 compression,
~150 kB per antenna, more than 10× lower mean squared deviation than
Gaussian, Airy, JimBeam, Eidos and EM simulation
([arXiv:2611.26713](https://arxiv.org/abs/2611.26713)). Its code and fitted
model are not stated as public.

## Why now

[uhf-scope.md](../uhf-scope.md) section 2.3: every beam model in
`python/rang/beam_holography.py` and `python/rang/beams.py` is L band only,
marked **BREAK at UHF**; the UHF holography
(`MeerKAT_U_band_primary_beam.npz`, 34.9 GB, CC BY-NC 4.0, DOI
10.48479/wdb0-h061) is the only measured UHF beam. The pipeline itself
applies no primary-beam correction, so this is needed by the simulator,
`rang.simtruth` and any later primary-beam step, not by `rang-core run` today.

## Oracle and data

- **Oracle:** the holography itself (de Villiers 2023, UHF), and the L-band
  holography where the paper's numbers can be reproduced first (the B1-0
  product, `outputs/b1-20261030-05-holography`).
- **Fit set:** every other holography channel; **held-out:** the remaining
  channels plus the band edges (544 MHz and the top channel), read once
  after the fit is frozen.
- **Arms:** (a) the existing `HolographyBeam` spline sampling of the full
  cube (the accuracy ceiling, zero compression); (b) the scaled-and-shifted
  base pattern (Zernike or spline base, fitted by least squares; rang need
  not use NIFTy); (c) a Gaussian with `1.02 λ/13.5 m` (`src/lib.rs:178`, the
  pipeline's current beam); (d) katbeam's `MKAT-AA-UHF-JIM-2020` (JimBeam,
  present in the installed katbeam 0.1, checked 2026-11-25; rang's wrapper is
  hard-coded to the L model, uhf-scope.md 2.3), fitted parameters as
  shipped; (e) the paper's model if its authors release it.

## Tolerance to freeze

- **Success:** on held-out channels, (b) has χ²/dof ≤ 1.2 against the
  holography noise and a main-lobe and first-sidelobe power error ≤ 1 % of
  peak, at ≥ 100:1 compression.
- **Null:** (b) is not better than (d) beyond the first null, or needs
  < 10:1 compression to meet the error bound.
- **Cost bound:** evaluating one antenna's beam on a 4,096² grid at one
  frequency in ≤ 0.1 s on one core.

## Matched comparison

The strongest baselines are arm (a) (full holography, no compression), the
UHF JimBeam (d), the published parametric model at this band, and the paper's
IFT model (e) if released. rang's Eidos coefficients are L band only; whether
an Eidos UHF fit exists was not checked. The novelty rule is not claimed: the method is published; this is a
port for a new band.

## Expected cost

About 2 days: fetch the cube to `D:\rang` (35 GB; the metrics file is
already on nash), fit, one held-out read. No heavy lock beyond the fetch and
fit (`--slots 4 --mem 16`).

## Owner decisions

- Whether #11 needs a UHF beam model before UHF data links arrive.
- CC BY-NC 4.0 on derived beam coefficients: may they ship in a wheel?
- Whether to ask the authors for their code or fitted model.

## Homework and draft protocol, 2026-12-05 (DRAFT, not frozen)

Task proposals-20 (#20; issue #61). Desk work only: nothing built, fetched,
run or measured. Ranking: [ranking-2026-12-05.md](ranking-2026-12-05.md).
Tags: [full] full text read (first 100 k of 114 k characters).

### What the paper did (Pashapour-Ahmadabadi et al. 2026, 2611.26713 [full])

- GAMBIT: one base beam (a correlated Gaussian field, NIFTy, variational
  inference) shared over frequency; per channel one scale factor and two
  centre shifts.
- Data: de Villiers (2023), DOI 10.48479/wdb0-h061, **L band,
  array-averaged, Stokes I**: 128 × 128 pixels over 8° × 8°, 1,024
  channels of which 900 are used; comparison up to 1,607 MHz.
- **χ²/dof ≈ 1 is reached with the noise set to 8e-4, about 5 × the
  measured σ_MAD of 1.57e-4**, and appears to be computed on the fitted
  data: no held-out channels are described. Residuals reach several
  posterior standard deviations near the first sidelobe.
- Mean squared deviation summed over the band about 0.0005 against 0.0042
  for Eidos, the next best; in the main lobe JimBeam beats Eidos.
- 400:1 is 60 MB to 150 kB per antenna. A break in the scale factor near
  1,391 MHz (a waveguide mode).
- Per-antenna and Jones (polarised) models are future work. Nothing on
  UHF.
- Code: the paper says "will be made publicly available upon
  publication". **A repository is public:** `MortezaPasha/GAMBIT-beam-model`
  (GitHub API, 2026-12-05: package `gambit` 0.1.0, created 2026-10-08,
  last push 2026-12-04, **no licence file**, depends on numpy and JAX). It
  ships the fitted L-band array-average Stokes I model (base beam 131 kB,
  per-channel scale and shifts for 900 channels 43 kB, Zernike
  coefficients 7 kB) and the code to rebuild a beam from it. The file
  list holds no fitting code. Its README: other bands "(e.g. S, UHF),
  single antennas and other Stokes parameters can be added later in the
  same way".

### Corrections to the stub

- **"χ²/dof ≤ 1.2 against the holography noise" is about 25 × stricter in
  χ² than what the paper reached** (it needed 5 × the noise), and the
  paper's figure is not a held-out one. As written the stub's success bar
  would fail for the paper's own model. The bar must be stated against an
  inflated noise fixed in advance, or as a mean squared deviation.
- "The paper's model (e) if released": it is released, for L band,
  array-averaged, Stokes I. It gives no UHF beam, and the fitting code is
  not in the repository. Arm (e) can run at L band (stage 0) as a tool
  (`pip install git+...`, optional, never vendored: no licence). The
  authors name UHF as a later addition, so an upstream UHF model may
  arrive without any work here.
- The 34.9 GB UHF file holds all antennas; the paper's 400:1 is per
  antenna on a 60 MB cube.

### Novelty, consumer, blockers

- No novelty claimed: a published method on another band. Against the
  novelty rule this is a port.
- **No consumer today.** `rang-core run` and gemclean apply no primary
  beam ([uhf-gate.md](../uhf-gate.md): "nothing in the chain applies a
  primary beam"); `rang.simtruth` simulates without one;
  `python/rang/dd_facets.py` uses a nominal beam. katbeam's
  `MKAT-AA-UHF-JIM-2020` is installed and unused because rang's wrapper is
  hard-coded to the L model: wiring it is hours of engineering and gives a
  UHF beam now.
- **Blockers:** CC BY-NC 4.0 on coefficients derived from the holography
  (roadmap: owner decision; ra-ng's licence aim is MIT, so shipped
  NC-derived coefficients would need a separate data file fetched at run
  time); the 34.9 GB fetch breaks glacier's 10 GB rule, so it goes on
  nash (within the 300 GB per-task allowance).

### Oracle, data, cost

- **Oracle:** the UHF holography itself (held-out channels), katbeam 0.1's
  UHF JimBeam as the published baseline, `gambit` 0.1.0 at L band (stage
  0) and at UHF if its authors add one.
- **Data:** `MeerKAT_U_band_primary_beam.npz` (34.9 GB, CC BY-NC 4.0); its
  layout (per antenna, per polarisation, grid) has not been read, only the
  metrics file is on nash.
- **Cost:** 2 agent-days; on nash `--slots 4 --mem 16`, a few CPU-hours
  (the paper gives no fit time; an 8k × 8k base beam evaluates in under a
  minute on 32 cores). No GPU.
- **Claim class (AGENTS.md):** an accuracy and storage claim about a
  model, no image or calibration claim: ordinary checks with a tolerance
  written in the pull request. The skeleton below is that tolerance.

### Draft protocol

- **Hypothesis.** A scaled-and-shifted base pattern fitted to the UHF
  holography reproduces held-out channels with a mean squared deviation at
  most 0.25 × JimBeam-UHF's over the measured extent, at ≥ 100:1 against
  the per-antenna cube.
- **Not claimed:** any image or calibration gain, per-antenna or polarised
  accuracy unless fitted, validity outside the holography's radius.
- **Stage 0 (L band, data on disk, no fetch):** reproduce the paper's
  order of magnitude on the B1-0 L-band product with rang's own fit (least
  squares on a Zernike or spline base): mean squared deviation within 3 ×
  the paper's 0.0005 summed over 856-1,607 MHz, with `gambit` 0.1.0's
  released model scored by the same code beside it. **Stop if not:** the
  simple fit is not the paper's method, and UHF waits for upstream.
- **Stage 1 (UHF fetch on nash).** Fit on every other channel; noise level
  for χ² fixed before the fit at 5 × the per-channel MAD, as the paper.
- **Stage 2, one held-out read** (the other channels and both band edges).
  - **Pass:** mean squared deviation ≤ 0.25 × JimBeam-UHF's; main-lobe
    power error ≤ 1 % of peak; χ²/dof ≤ 1.5 at the fixed noise;
    ≥ 100:1; one 4,096² evaluation ≤ 0.1 s on one core.
  - **Null:** not better than JimBeam-UHF beyond the first null: ship the
    katbeam wiring only.
  - **Failure:** worse than JimBeam-UHF in the main lobe.
- **Owner decisions:** the licence of derived coefficients; whether
  anything in v0.6.0 needs a UHF beam; whether to wait for upstream's UHF
  model or ask its authors (and for a licence on the repository).

### Assessment

P(pass under this rule) about 0.6: it is a fit to smooth data and the
paper shows the form works at L band. Value is low until something applies
a beam, and two blockers are the owner's. **Recommendation: wire katbeam's
UHF JimBeam now as ordinary engineering; hold the fit until a consumer
exists, and watch `GAMBIT-beam-model` for a UHF model and a licence.**
