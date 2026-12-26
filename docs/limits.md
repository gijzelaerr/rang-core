# Known limits

What snelkat does not do, and where it is known to differ from the tools it
was checked against. Each item links the report that measured or decided it
(owner decisions: {gh}`research/finish-plan.md` section 7). No novelty is
claimed: snelkat is checked for parity with CASA, QuartiCal, Tricolour and
WSClean, not shown to beat them.

```{important}
**Acceptance on real data, L band, as of 2026-12-21** ({gh}`research/v030-readiness.md`;
UHF is under Scope).
E2-B (LUNO, full polarisation) and E2-A (ESO 137-006, Stokes I) have reported:
the gates they miss are listed below and in `CHANGELOG.md`
({gh}`research/e2b-misses.md`, {gh}`research/e2-acceptance.md` 9.13). E2-A is
not passed as frozen; its gate 3b is a limitation with its cause
({gh}`research/e2a-3b-k.md`). E3 (CARACal's shipped MeerKAT strategy on the
same data) has measured E2-B (CARACal 6,926 s against snelkat 6,195 s; branch
`e3-caracal`); E2-A (E3-A) was started on nash in November and has no recorded result. E2-N (native data, issue #7) is not met as frozen: 17 of 25 rows
({gh}`research/e2n-native.md`). Absolute polarisation angle is stated as a
limit, not solved (below).
```

## Known problems in 0.7.0

**GeMClean can report `Threshold` at the mask level (issue #675).** This
affects CLEAN with `-auto-mask` or `-abs-auto-mask` and no `-auto-threshold`,
with a lower absolute `-threshold` (also called `-abs-threshold`) or with none
(the final threshold is then 0 Jy).
In `-major-iteration-mode single`, CLEAN always keeps the mask threshold.
In the default `dual` mode it keeps it when the loop that finishes the mask
reaches `-mgain` or otherwise leaves no gain for a continuation. Check the
final residual peak **inside the mask**. It can still be near the mask
threshold even though the stop reason is `Threshold`.

In a test with `-abs-auto-mask 0.405 -threshold 0.002` in dual mode, the
peak was 0.398 Jy. Adding `-auto-threshold 0.01` brought it below 0.002 Jy.
When both thresholds are set, the higher of the absolute and noise-based
values governs. The default `image.auto_threshold` of 3 protects `snel image`
and `snel run`. The fix is for 0.8.0.

## Scope

- **Not a validated replacement for CARACal (issue #430,
  {gh}`research/caracal-compare-430.md`).** Comparable with CARACal 1.2.2 on one
  UHF selfcal and imaging cut, a development row, and only with GeMClean's
  `-major-iteration-mode single`. The full UHF chain (R1) and the flagging
  comparison (R-F) were not run, the L-band chain (R2) is not gated, and the
  held-out L-band block (R3) has no CARACal arm. snelkat's calibration and
  flagging were not gated against CARACal's. The missing rows are issue #605
  (v0.8.0).
- **MeerKAT L band; UHF not yet validated.** The UHF gate
  ({gh}`research/uhf-gate.md`) is not met as frozen: on the two public tracks
  snelkat's K, Xf and calibrator composites differ from CASA's by more than the
  tolerances, while its flags equal Tricolour's cell for cell. Every row of both
  tracks is read (H on 2026-12-04, issue #11); gate 4 waits for H's CARACal arm.
  The missed rows without a known cause are issue #530.
  S band runs and is not validated: both blocks, S0 and S1 (1750-2844 MHz),
  read B by {gh}`research/sband-gate.md` section 9, with three rows not met
  (3a, S0 460 of 4.33e9 cells and S1 46 of 2.18e9; 3c dirty L∞ 6.4e-4 and
  5.35e-4 against 1e-6; S0's held-out flux transfer on scan 35 +2.05 to
  +2.28 % in 2250-2550 MHz against 2 %); S2-S4 are not covered and the
  CARACal S arm was not run (issue #18). A stage
  given channels outside 856-1712 MHz runs with one warning that names this
  page, the band it detected and that band's gate note. PKS 0408−65 has a flux model (setjy standard `caracal`,
  CARACal's 2016 cubic, valid from 843 MHz, so it refuses most of UHF; there
  `calibrate.model.source: manual` with `flux_jy`, `spix` and `reffreq_hz` from
  `snel.fluxstd.CARACAL_0408` is what CARACal gives CASA), and the UHF gate
  calibrates two public UHF tracks with it ({gh}`research/uhf-11.md`,
  {gh}`research/uhf-gate.md`). Data from other
  telescopes runs with a warning, untested ({gh}`research/meerkat-scope.md`).
- **Native MeerKAT data: tested once, not met as frozen.** E2-N (SARAO
  1735268787, L band, observatory-phased) runs end to end but meets 17 of 25
  rows: 3a (73 flag cells), Xf p95 (2.085° against 2.0°), the K/G/B composites,
  3c, the J1744−5144 χ and the target's compact scatter (13.3 % against 1.5 %)
  miss. The data are observatory-phased, so K, KCROSS and Xf are near-null and
  their real-size solve is untested. The CASA reference flagged 19 of 62
  antennas in its delay solve because the oracle gave CASA the post-`extendflags`
  flags, not those snelkat solved on, so the K-downstream misses were partly an
  oracle defect. The corrected CASA rerun puts the 3b rows within tolerance;
  outside remain the J1744−5144 χ (4.88° against 1°) and the target's compact
  scatter (2.40 % against 1.5 %) ({gh}`research/e2n-followup.md`). Gate 3c
  is not met with snelkat's channel averaging; the loss is explained, and
  GeMClean reports it ({gh}`research/gate3c-averaging.md`). With a component
  cap that cannot bind, GeMClean against WSClean 3.7 still scatters 1.20 %
  (limit 1 %), 1.00 % above WSClean against itself (limit 0.5 %), and no
  stratum carries the excess ({gh}`research/gate3c-e2n.md`). A simulation
  from E2-N's own model does not reproduce the per-source difference
  (Spearman 0.01); capping both imagers at 6 scales cuts it 15 % only, and
  both share about 2.5 % error against truth, four times their disagreement
  ({gh}`research/gate3c-attrib.md` section 11). It stays a known limitation. The polarisation claim still rests on LUNO (processed
  data) plus simulation ({gh}`research/e2n-native.md`, issue #7).
- **Direction-dependent calibration is library code, not a stage**
  (`snel.cal_gain.solve_dd`, `snel.dd_facets`; issue #15). On the real
  ESO 137-006 field it reads at oracle level against QuartiCal 0.2.7 and
  WSClean 3.7, but facets below half the nominal beam hold no calibrated
  flux, and facet flux against RACS is not claimed: single apertures depart
  by −132 % to +64 %. By aperture kind (issue #66): for compact sources of
  25-37 mJy the spectrum is not the cause, resolution matching and the disc
  estimator contribute and the rest is what the minor cycle gives on simulated
  sources of known flux; two broad RACS-low Gaussians are largely missing from
  the MeerKAT data, not through spectrum, resolution or the minor cycle, and
  catalogues cannot test them (RACS images would); the extended source
  RACS_1633-62A_6802 is 11-29 % low outside its pinned core, depending on its
  spectrum
  ({gh}`research/dd16-real.md`, {gh}`research/dd-flux-racs.md`,
  {gh}`research/racs-66.md`).
- **MSv4 stores** (issue #5): `flag`, `calibrate`, `apply` and `image` take a
  store written by xradio or xarray-ms. `calibrate` takes `complex` terms
  only, with a `unity` or `column` model (K, B, F, the polarisation terms and
  setjy are refused on a store); `selfcal`, `write_model` and GeMClean's
  memory limit are refused or unchecked; chunk tasks re-read the store
  (402 s against 25 s at `chunk_rows` 7) ({gh}`research/msv4-calibrate.md`,
  {gh}`research/msv4-apply.md`, {gh}`research/msv4-image.md`).
- **No learned flagger.** `snel flag` runs the Tricolour port only
  ({gh}`research/f3-flagger.md`). The learned-stage contract is in place
  ({doc}`learned`), but no weights file ships (below).
- **GPU paths need a source build** with the core's `gpu` feature; the wheels
  are CPU only ({doc}`installation`).
- **GPU tolerances.** The f64 GPU gridder agrees with the CPU path to 1e-10 of
  the image peak on the comparator inputs and 1e-12 on the unit tests
  ({gh}`research/x2-wgpu.md`, criteria 4 and 7); the PSF normalisation is
  derived from the GPU PSF and is not bit-equal (2-4e-16 relative). The f32
  path (`SNEL_GRIDDER_GPU_PRECISION=f32`) is held to 1e-4 of the peak only,
  outside the f64 bound. The GPU FFT takes padded sizes whose prime factors
  are at most 13; other sizes are refused, except in lightcurve snapshots,
  which pad up to the next supported size on both devices (issue #400).
- **GPU parity runs only on a host with an adapter.** CI has none: there the
  GPU tests report `GPU parity: not run` rather than pass, and
  `SNEL_REQUIRE_GPU=1` makes them fail instead (issue #368). The scheduled run
  on the GPU host is `tools/gpu_parity.py` (issue #405).

## Learned stages (0.4.0)

0.4.0 adds the contract for learned stages ({doc}`learned`): the `learned:`
key, ONNX weights files, refusal and the interpreter. It does not add a
learned stage that you can turn on:

- **No shipped weights.** No flagger passed its gates (issues #40, #64):
  - F5: targets outcome F, calibrators stopped at the label audit
    ({gh}`research/f5-flagger.md`).
  - F6: F as well ({gh}`research/f6-flagger.md`). It passed every gate on SARAO
    validation but failed on the older LUNO and ESO137 sets, where the
    calibrators flag 16.9 × the Tricolour port's cells.
  - F7 (0.5.0): F for both classes. Targets passed validation and failed
    three gates on the one held-out read ({gh}`research/f7-flagger.md`).
  - F8 (issue #64): F on validation for both classes; no held-out set was
    read ({gh}`research/f8-flagger.md`).

  Every `learned:` mode other than `off` therefore needs your own weights file
  and, without passed gates, `force: true`.
- **The learned pilots were null or failed:**
  - warm starts for the gain solver saved only 8-15 % of iterations, so no
    network was tried (DL4a, issue #41, null);
  - learned clean masks needed 19-20 % fewer convolutions on real scans but
    reached equal quality in 0 of 5 cases (DL4c, issue #43, null);
  - an iterated learned deconvolution step put +0.07 to +0.12 of false flux
    against +0.01, on 270 held-out fields (DL4b step 0, issue #42, outcome F).
- **The interpreter runs `Conv` and `Relu` only.** A weights file with any
  other operator is refused at load. Exports must be NCHW, without the
  Transpose, Gather or Identity nodes that torch's exporter can add.
- **Retraining for another configuration** (1k channels, a core-only
  sub-array) has a procedure ({doc}`agents/retrain-a-stage`), dry-run
  on F5 only. Its agent test waits for a stage that passed.
- **`learned:` on `apply`** is a hook with no network.

## Flagging

- The Tricolour port differs from Tricolour on 530 cells of A1 (413 of them
  from the port's float64 transform against Tricolour's complex64 pocketfft,
  about 2 ulp at a threshold); accepted ({gh}`research/e2-acceptance.md`).
  `uvcontsub_flagger`'s `transform_precision: complex64` reproduces
  Tricolour's transform bit for bit (issue #185), and since issue #548 its
  residual modulus as NumPy's FMA kernel (Tricolour on an FMA CPU). The host
  read with #185 alone left 460 of 530 A1 cells and 228 of 506 S-band cells,
  all traced to the modulus; the re-read with #548 is not done. Tricolour's
  own flags differ on CPUs without FMA.

## Calibration

- **Reference antenna.** CARACal's polarisation strategy 1 is kept with its
  limit: on A1's truth every reference antenna but m000 makes the X-Y phase
  drift 13-22° rms ({gh}`research/e2-acceptance.md`).
- **K offsets are not written to the K table**; G absorbs them, so a K table
  applied alone lacks them ({gh}`research/c2c-bandpass.md`). The default
  delay error (`calibrate.k_error: diagonal`) is low by a factor 1.2-2, more
  where a pre-applied bandpass left the weights as they were
  ({gh}`research/c2b-delay.md`); `calibrate.k_error: sandwich` (issue #101)
  matches the delays' scatter over noise draws to about 10 % on simulated
  arrays (`tests/test_k_error_101.py`) and is off by default until a batch
  run on main reads it on real data.
- **K reference antenna (issue #53, {gh}`research/k-refant-53.md`).** CASA's
  K uses the first refant only and never re-references, so it flags an antenna
  without an unflagged baseline to it, and a whole interval where the refant
  has no data. With `refantmode: flex` (the default) snelkat falls back along the
  refant list (then to the best-connected antenna) per interval, and solves an
  antenna connected to the reference through other baselines. So snelkat can
  solve K where CASA leaves it flagged; `refantmode: strict` is CASA's rule.
  The table's reference per interval is in the solve's `refant_used`; the K
  table's `ANTENNA2` stays -1, as CASA's. Measured on native data through
  `snel run` (issue #60, {gh}`research/k-fallback-60.md`): on E2-N with 19
  antennas cut off from the refant m022, flex flags no K solution and agrees
  with CASA K at m058 to 4.6e-4 ns (median); strict loses those 19 and 31 % of
  G, Gsec and F.
- **Empirical weights (`apply.reweight`, off by default; issues #55, #48,
  {gh}`research/weights-48.md`).** `stokes_v` with the default `clipped`
  statistic follows known noise to 0.2 % of the block-ideal efficiency on
  simulations, with or without 1 % of strong RFI. On E2-N (native L0) it lowers
  the thermal noise of natural weighting by 1.7-3.6 % against the raw L0
  weights (calwt is worse than raw), but its variance over a scan also takes up
  slowly varying V on baselines under 150 m (up to 2x the noise), so it
  down-weights them: on the target it costs 5 % in rms at Briggs -0.5 and about
  5 % of source flux. Use it with natural weighting and check the quintile test
  first. A block with fewer than `minsamp` samples in a field with a single
  short scan can get weight 0. `config check CONFIG MS` and `run` warn about a
  field that cannot reach `minsamp`, apply warns about one left at weight 0,
  and image refuses to image it (issue #475).
- **Unit weights written into the MS (`data.write_weights`, off by default; issue #48,
  {gh}`research/calwt-48.md`).** With `data.weights: uniform` it writes CASA
  `initweights(wtmode='ones', dowtsp=True)` at apply, as CARACal's `prep.specweights:
  uniform`, equal to CASA bit for bit. CASA removes SIGMA_SPECTRUM; snelkat cannot remove a
  column and writes 1 there instead (the same weights after any later calwt). The original
  weights are lost. On native L0 the effect depends on the block ({gh}`research/calwt-l0-48.md`):
  in natural-weighting thermal noise on the target, unit weights were 3.7 % worse than katdal's raw
  weights on E2-N (L band, full band) and 2.4 % better on a 68 MHz mid-band cut of UHF block
  1752418159, whose raw weights over-weight their top quintile by 1.34 there; the dirty V image rms at
  Briggs -0.5 moved by under 3 % on both (on E2-N that image is not noise-limited). Run the
  quintile test of `apply.reweight` on your own block before choosing. Turning the key on for an MS
  snelkat already calibrated needs `snel run --force all`.
- **Solution TIME** differs from CASA's by up to 0.054 s (0.41 s with
  `combine`); it is reported, not gated, until CASA's centroid weighting is
  ported ({gh}`research/c2a-gain.md`).
- **Absolute polarisation angle χ is a stated limit, not gated.** On LUNO's
  3C 286 the RM-corrected χ(λ²=0) is 29.4°, 3.6° from 33°, snelkat equal to CASA
  ({gh}`research/chi-offset.md` section 11). On LUNO's calibrator product use
  FEED's stored receptor angle 0 (leave `feed_angle_rotation` unset): the
  fitted angle is +8.2°, which excludes CARACal strategy 1's −90; −90 suits
  stores holding −90 such as ESO137. On held-out 3C 286
  simulations snelkat's Xf differs from CASA's by 0.054° (median; issue #33).
  The cause is CASA's `calwt` weighting of the Xf solve; `calibrate.xf_calwt`,
  on by default since 0.7.0 (issue #458; `false` gives the old weighting),
  takes the gap to 0.012° ({gh}`research/xf-gap.md`;
  the other solve types: {gh}`research/calwt-terms.md`). E2-B's 1830−211 χ, transfer χ and 0.30 %
  leakage misses are in {gh}`research/e2b-misses.md` sections 5-7.
- **Parallactic angle in memory only.** `feed_angle_rotation` is applied in
  memory and FEED is not rewritten: CASA reading a snel-calibrated MS whose
  FEED holds 0 applies a different P with `parang=True`
  ({gh}`research/c6w-polwire.md` section 7).
- **Xf branch jumps at UHF (issue #527).** Where a calibrator's polarised
  fraction is low (3C 286, 680-750 MHz) the cross-hand phase can jump by 180°,
  which flips Stokes U and V on the target. The solve warns and records
  `branch_jumps`; `branch: continuous` on the Xf term joins the branches and is
  off by default. The cause is open.
- **Overwritten weights (issue #540).** snelkat keeps the MS's own weights as
  `snel_original` before it changes them. Weights that rang-core 0.6.0 or
  another tool overwrote are not rebuilt from SIGMA_SPECTRUM.
- **Unknown-polarisation strategies (issue #97)** match CASA on a simulation;
  the whole chain on real data is not run.
- **Pre-averaging**, off by default. `calibrate.average_time` and
  `selfcal.average_time` average in time before a solve, as CASA does, which
  differs from CubiCal's estimator. Gpol, KCROSS, Xf and Df with the
  parallactic angle applied never average across scans or more than 5° of
  it ({gh}`research/xf-avg-fix.md`); `calibrate.average_freq` is CASA's
  frequency pre-averaging of the G, Gsec, F and Gpol solves (K, B, KCROSS,
  Xf, Df and selfcal unchanged; {gh}`research/e2-average-freq.md`)
  ({gh}`research/e2-acceptance.md`). `calibrate.casa_phase_weights` (needs
  `average_freq`) gives the calmode `p` solves (Gpol) CASA's phase-only
  weighting instead of QuartiCal's ({gh}`research/e2b-misses.md` 9.26).
- Options refused for now: `solnorm: true`, `calmode: a`, `gainfield` on
  pre-applied tables, `complex` terms mixed with K, G, B, A, F; complex gains
  are never transferred to a target (`snel config check --all CONFIG`
  refuses those the configuration sets, for every stage).
- **SDP solutions (`sdp-cal`, `sdp.cal` K, B, G).** Validated against katdal
  0.24 on a synthetic MVFv4 archive only, where they agree to 5e-6
  relative at most. They are not yet checked on a real archive block. That
  check moves to v0.8.0 (issue #395).

## Self-calibration

- **Sd can stall (issue #534).** The delay-and-offset step shrinks with the
  visibilities' signal-to-noise, so noisy solves stop at 50 iterations before
  they converge (12 % of the solutions converged on #430's R3). Read
  `converged_fraction` in the selfcal summary.
- **Model absorption.** On simulated truth the loop does not meet its truth
  limits: the model absorbs part of the gain error, and masks do not lift it.
  Accepted for 0.2.0 (issue #124; {gh}`research/c5-selfcal.md`,
  {gh}`research/c5b-selfcal-masks.md`).
  More rounds, longer first intervals and a phase-only first round do not
  meet the truth gate either ({gh}`research/selfcal-arms.md`).
- Model writing, multiscale and self-calibration with Stokes Q, U or V are
  refused ({gh}`research/g9-stokes.md`).

## Spectral line (`line` stage, issue #218)

The `line` stage runs CARACal 1.2.2's line worker in snelkat's steps when
`run.stages` lists it ({gh}`research/l1-line-gate.md`). `snel line caracal
FILE` maps a CARACal line section onto the `line` keys and names every key it
refuses. Gate L-1 (issue #192) read the chain on one ESO 137-006 cut, where
every row that was run passes; SoFiA-2 parity, injected sources, cost and the
second data set (MIGHTEE COSMOS) were not run.

**32k data (issue #194).** There is no ingest that cuts a channel range from a
32k archive with SDP's L1 calibration applied, checked against `mvftoms -C -p
--applycal`. `snel ingest --channels` cuts channels without applying it, and
`snel sdp-cal` writes the solutions as tables.

Refused, by CARACal key:

- **Steps not ported:** `sunblocker`, `sharpener`, `flag_u_zeros` (issue #198),
  `flag_mst_errors` (use `flag.line_safe`, issue #196), `pb_cube` (L11),
  `addmodelcol` (use `snel line subtract --add`), `do_sourcefinding` (use
  `snel line sofia`).
- **Imaging:** `make_cube.image_with: casa`, `binchans` other than 1,
  `wscl_onlypsf`, `wscl_user_clean_mask`, `wscl_nrdeconvsubimg` other than 1,
  `wscl_beam` (per-plane beams go to the BEAMS table), `wscl_noupdatemod: false`,
  `stokes` other than I, `spwid` other than 0.
- **Regridding:** `mstransform.doppler.mode` other than `frequency`, `veltype`
  other than `radio`, `mstransform.col` other than `corrected`,
  `uvlin.exclude_known_sources` (give `line.uvlin.fitspw`).
- **Masks:** SoFiA-2's `scaleNoise.mode` other than `spectral`, its
  reliability, dilation and maximum sizes; the smooth+clip mask is snelkat's own
  Rust implementation, checked against a NumPy reference in CI and against
  SoFiA-2 2.7.1 only at gate L-1.
- **imcontsub:** more than one order or segment length (one iteration).

Regrid weights follow CASA 6.7 mstransform (`line regrid --weights casa`, the
default): WEIGHT_SPECTRUM picked or interpolated as the data, times the output
over the input channel width; `--weights propagated` gives the inverse of the
propagated variance instead. On an MS with several fields CASA Doppler-corrects
every row with one direction (not each row's field); snelkat uses each row's
field, so compare one field at a time.

`gemclean -doppler-factors` (issue #226, off unless given) grids each
visibility at its own frame frequency instead of regridding the MS. It takes
one MS, Stokes I and no `-channel-range`, `-average-channels`,
`-channels-out`, `-start-model` or model column update, and holds one entry
(uvw, value, weight) per visibility, about three times the Stokes I read. On
a simulated track its `bin` mode equals a nearest regrid at the input
channel width (and `split` a linear one); output channels wider than the
input channels behave as regridding first, then averaging
({gh}`research/gridder-doppler-226.md`). Nearest regridding onto CARACal's
`changrid: auto` grid shifts a line by half the track's Doppler drift (0.33
km/s at 26 kHz channels in the simulation) unless the drift spans a whole
channel (issue #539; `linear` interpolates).

Differences from CARACal's defaults: `line.qa` is on (CARACal's
`predict_noise` is off), and the stage images the run's MS (one field,
`line.field`), not a split target MS. The convergence rms is the rms of the
whole restored cube.

## Imaging (GeMClean)

- **The default `dual` major-iteration mode leaves faint flux in the residual
  (issue #596)**, as WSClean 3.7's default does: the automatic mask freezes after
  the first minor loop, and on #430's R0 11 % of the model flux stays behind.
  `-major-iteration-mode single` (in a run: `image.extra_args`), WSClean 3.6's
  behaviour, closes it.
- **A crash on a 10.6 h track (issue #57)**, 3.6e9 visibilities, seen by one user
  and not reproduced. Worker stacks are 64 MiB since 0.6.0; the cause is open.
- **The imaging floor, in part unexplained.** On the real pilot the residual
  floor is 40-60 × thermal in every imager tried, WSClean included. Steady
  antenna gains are its main cause: on floor-3's subset one phase-only
  self-calibration round takes the floor from 1,073 to 379 µJy (share 0.88
  under floor-3's standard; floor-4 gives 0.83 under imaging-floor's full
  criterion). Of the remaining 379 µJy, 8.6 × thermal, deconvolution depth
  and spectral modelling are confirmed on a held-out scan (D_h 0.201 and
  0.474), and masked Högbom to 0.3 mJy after the round explains 0.717 of the
  held-out excess; the rest is not explained, and no default changes yet
  ({gh}`research/floor-3.md`, {gh}`research/floor-4.md`,
  {gh}`research/floor-5.md`, {gh}`research/floor-6.md`,
  {gh}`research/imaging-floor.md`).
- **Memory** is 2.0-2.4 × WSClean's on the pilot at 512 channels in Stokes I
  ({gh}`research/g7-defaults.md`, on glacier, a Windows desktop with WSL 2; a rerun
  on nash is planned). Joined IQUV at 2048², 8 channels on E2-B's
  fields peaks at 7.7 GiB on the large fields and 5.7 GiB on J1833−2103:
  `-reorder` is the default with `-join-polarizations`, and writes temporary
  files beside `-name` (or in `-temp-dir`), about 28 GB on the large fields,
  which a killed run leaves behind. `-no-reorder` keeps everything in memory
  (16.5-16.9 GiB on the large fields, about 5-8 % faster)
  ({gh}`research/gemclean-memory.md`, {gh}`research/gemclean-memory2.md`,
  {gh}`research/gemclean-memory3.md`). Those figures predate two later
  passes: on E2-N J1331+3030 at the same size the peak is now 3.25 GB, 2.31 ×
  WSClean 3.7's ({gh}`research/iquv-mem.md`, {gh}`research/iquv-mem2.md`).
  The beams' spectra and the residuals are then read from the temporary
  files in every resync (4.3 GB per resync at 2048² × 8 channels × IQUV): the
  run counts on the host's page cache, and a host without memory for it
  reads them from the disk, which was not measured.
- **Multiscale's Fourier resync** (the default): the same image as the per-loop
  resync up to rounding, not byte for byte, for a third cache (4 channels: 0.2 GiB
  more at 3,072² with limit 8 and 1.0 with limit 44, 0.8 at 4,096²; at 6,144² 2.8 with limit 44 and
  none with limit 20, where the caches shrink to the limit; the wall time was 11 to 24 % lower in exclusive runs).
  The figures of this entry are the f64 path's (`-multiscale-double`), not re-measured for the default.
  Its estimate at 6,144² is 19.4 GiB with 4 channels and 31.1 with 8, per loop 18.8 and 32.2. A clean into noise or artefacts
  can give another model after any change of 1e-6 in its input, whatever caused it: 0.14 % in net
  flux on one real field, 31 % on an image with no source ({gh}`research/selfcal-sensitivity.md`).
  `-no-multiscale-fourier-resync` (`image.multiscale_fourier_resync: false`) is the
  per-loop resync. `-multiscale-shape gaussian` always uses it
  ({gh}`research/p10-fourier-minor.md`).
- **Multiscale's minor loop is single precision by default** (since 2026-12-06):
  f32 transforms and f32 twice-convolved PSFs, with images, model and major
  cycles in f64; 1.55 times faster and 4.9 GiB less at 4800² with 6 channels.
  Not the bytes of 0.5.0. At a dynamic range of 12,000 (ESO 137-006) the image
  differs from the f64 one by 0.10σ off source and 0.99σ on source, as two f64
  runs that differ only in rounding do (0.11σ, 1.03σ). At 170,000 (J1939-6342)
  it differs 1.3 to 1.5 times as much as rounding does (0.93σ against 0.62σ on
  source), with rms +0.4 to +0.5 %; an extended source at that dynamic range is not
  tested. `-multiscale-double` (in a run, `image.extra_args`) gives the f64
  path; use it above about 1e4 when sub-σ differences on the brightest sources
  matter. Nothing switches by itself
  ({gh}`research/speed-research-2.md` 4c-4e).
- **Multiscale over-estimates compact sources**: a median +9 to +18 µJy on
  sources ≥ 20σ_ap on DF5-O's field, in WSClean 3.7 and GeMClean alike; no
  tested setting fixes it on both fields. Automatic scales come nearest;
  Högbom is unbiased at 7-11 % higher residual RMS
  ({gh}`research/multiscale-flux-fix.md` 8.1).
- **A FITS mask with multiscale confines the component centres, not the
  flux**, as in WSClean 3.7 and radler. The scale shapes of centres inside the
  mask reach outside it. With extended emission outside a mask of small
  islands, the large scales take that emission up: after one major iteration
  on a simulated sky, 2.7 Jy lies outside a 3,394-pixel mask in GeMClean and
  2.9 Jy in WSClean. Cleaned deep (about 1.6σ), both imagers can diverge. When
  nothing may be cleaned outside the mask, use Högbom, cap the scales, or give
  `-fits-mask-scales`, which places a scale only where its whole shape lies in
  the mask. Scales wider than the mask's islands are then not used: on
  ESO 137-006 with a 4σ mask the model outside the mask went from 15.4 Jy to
  round-off and the residual rms rose by 23 %
  ({gh}`research/gemclean-ms-mask.md`, issue #35; {gh}`research/mask-scales.md`).
- **A start model is never taken back.** With `-start-model` a component of the earlier image stays in the model
  unless negative components cancel it. The automatic mask's second phase
  covers the earlier image's masks only when that image saved them
  (`-save-masks`); otherwise only what this run
  adds, with a warning. `-dirty.fits` is the residual of the start model.
  Stokes I only; masks of channels cleaned one by one are not carried.
  In selfcal, starting each image from the one before was measured as a null
  and is not offered
  ({gh}`research/selfcal-warm-start.md`).
- **Joined polarisations peak on the linear sum**, as WSClean 3.7 and radler
  do: with `-pol QU -join-polarizations`, components whose Q and U cancel are
  not cleaned ({gh}`research/g9-stokes.md`, {gh}`research/v030-readiness.md`
  section 4).
- **Cleaned images against WSClean (gate 3c, issue #409)**: compact-source scatter 1.18 %
  on E2-B with the mask (bound 1 %), and 3.6 % on E2-A, where 512- against
  4,096-channel smearing lowers the ratios with radius
  ({gh}`research/e2b-misses.md` 9.29, {gh}`research/e2-acceptance.md` 9.14).
- **Images are not byte-identical across platforms**: native Windows and
  Linux builds differ in every file, and no tolerance across them has been
  measured ({gh}`research/g4-masks.md`).
- Refused options include `-fit-spectral-log-pol`, squared channel joining,
  XY, YX and circular polarisations and `-link-polarizations`
  ({gh}`research/g3-spectral.md`, {gh}`research/g9-stokes.md`).
- `gemclean` writes the model column by default, as WSClean does; pass
  `-no-update-model-required` when imaging a shared MS. `snel image`
  writes MODEL_DATA only with `image.write_model: true`
  ({gh}`research/g6-predict.md`).

## Data safety and platforms

- **Table lock.** Linux and macOS take casacore's `fcntl` lock, Windows a
  `LockFileEx` lock; on Windows a casacore process inside WSL does not see
  snelkat's lock ({gh}`research/ms-lock-windows.md`). The macOS lock has passed
  the build and the Linux tests but has not yet run in a two-process test on
  macOS (issue #370). `snel` refuses a second command on the same run
  directory on every platform ({doc}`concepts/ingest`).
- **Interrupted writes can leave a partial column** (issue #646).
  GeMClean marks model writes as described below. Other writers, including
  applies and weight steps, can still leave a mixture of new and old rows
  without an indication in the Measurement Set. A new column can be partly
  uninitialized. Complete the failed step before using its output. For an
  in-place apply, restore the original flags and weights and start again
  from DATA. Repeating it directly can apply the same correction twice.
- **Memory limit.** `data.memory_limit_gb` is 8 GiB by default (`auto`
  reads the booking, cgroup, Slurm job or host; PBS resources are not read); flag,
  calibrate and apply read in chunks within it. GeMClean refuses an image
  whose peak estimate is above it, naming the figure, with one
  polarisation on the single-image path and for `multiscale` with several
  output channels; other paths are not checked
  ({gh}`research/gemclean-memlimit.md`, {gh}`research/multiscale-memlimit.md`).
  On a 300 s cut 6,144² is estimated at about 19 GiB with 4 channels and 31 with 8. A self-calibration Sp or Sa
  solve whose solution interval does not fit (the default `solint: inf` on
  a long scan) is streamed through a scratch file beside the MS, 92 bytes
  per unflagged visibility, with the same solution
  ({gh}`research/selfcal-memory.md`); Sd and the CASA-rule solves still
  refuse such an interval. Channel-chunked solves on
  whole-array data are slow: 30-52 min per arm in W3b, before the channel
  sliced read, which is 2.1-2.2 × faster on the polarisation sets
  ({gh}`research/w3b-chainchunks.md`, {gh}`research/sliced-read.md`).

### Interrupted MAIN writes (issue #682, through step 2a)

GeMClean marks the model column for `-predict` and for the model update
after imaging. This also covers `snel.core_model.write_model_data`. If a
read reports `SNEL_PENDING`, rerun the indicated command with the original
inputs, working directory and all members of the prediction. For a Python
write the error gives the Python call. Treat commands stored in an MS as
data and check paths and options before using them.

The public MAIN keyword travels with a closed MS. Each prediction marks
its local physical rows, mapped channels and every correlation, including
the cross-hands it zeros. A new column is pending everywhere, even before
creation. Only the same selection can finish its zero initialization.
Another prediction can repair part of the selection. Other cells stay
blocked, even when a chunk write preserved their old bytes.

GeMClean preflights every MS and marks them all before changing any data.
It syncs and reads the results back before clearing any member. Each begin
and finish replaces `table.dat` atomically and increments the signed 64-bit
MAIN keyword `SNEL_REV`. A kill between clears can leave a completed
member readable and another blocked. Rerun the joint command. On Windows,
close readers of `table.dat` if access is denied. A failed begin changes
no model data. An unsuccessful replacement at finish leaves the mark.
A successful replacement stands even if the process dies before reporting
success.

This guards later opens in snelkat. Handles opened earlier can miss the
mark. Locks and cache invalidation across processes are unchanged. CASA,
WSClean and python-casacore may read mixed old and new values from a marked
Measurement Set. This does not detect pre-existing damage, lost keywords,
storage failures or power loss. Other writers including applies still have
the interruption risk above. There is no automatic recovery.

The keyword in `table.dat` is one UTF-8 JSON string shorter than 1 MiB
(1,048,576 bytes). Its absence means no mark. This example uses a dummy
digest and marks two rows of a planned or existing column.

```json
{
  "version": 1,
  "nrows": 32,
  "row_digest": "0000000000000000000000000000000000000000000000000000000000000000",
  "attempts": [{
    "id": "A7",
    "operation": "apply",
    "columns": [{
      "name": "CORRECTED_DATA",
      "dtype": 9,
      "shape": [4, 8],
      "runs": [{
        "rows": [2, 8],
        "bitmap": [9],
        "channels": [[3, 5, 10]]
      }]
    }]
  }]
}
```

- `nrows` must match the effective table row count. `row_digest` is the
  lowercase hexadecimal SHA-256 of the ordered row identifiers. For each
  physical row use little-endian TIME (binary64) followed by ANTENNA1,
  ANTENNA2, FIELD_ID, DATA_DESC_ID, SCAN_NUMBER, ARRAY_ID, OBSERVATION_ID,
  FEED1 and FEED2 (signed 32-bit integers), with no separators.
  Readers check the syntax. A model writer checks the digest under its
  writer lock and refuses a changed row identity.
- Attempt IDs are unique. Each attempt names an operation and lists each
  affected column once. All attempts for a name agree on its casacore scalar
  type code (e.g. 0 Bool, 7 Float, 9 Complex) and cell shape in casacore
  order. Use `[]` for scalars, `[ncorr]` for row weights and
  `[ncorr,nchan]` for spectra and visibilities. Missing axes have extent
  one. The limit is 64 correlations. The reader checks the type, rank
  and any fixed shape declared in the header.
- A model operation records `model init` or `model update`, the SHA-256
  of the exact selected column specification, then ` | ` and the rerun
  command. The digest distinguishes a matching retry from a different
  selection when the refusal mask had to cover additional cells. The
  writer checks the size of both records before starting. If the exact
  remaining repairs cannot fit, it refuses before changing the MS.
- Row and channel intervals are zero-based, half-open, nonempty, sorted,
  disjoint and in bounds. The optional bitmap selects physical rows in
  the run, starting at bit zero of byte zero. Omit it or use an empty list
  for all rows. Otherwise supply one byte per eight rows rounded up, with
  at least one selected row and zero padding bits. Each channel triple gives
  the first channel, exclusive end and nonzero correlation mask, low bit
  first. The example selects rows 2 and 5, channels 3 and 4, correlations
  1 and 3.
- A malformed record, unsupported version or inconsistent coverage stops
  reads. A valid record blocks the union of its attempts. Overlap is
  checked against the actual table read, including definedness probes.
  A caller that reads a whole chunk before filtering it can therefore
  encounter a refusal outside its final selection. A missing column cannot
  silently default to another column while pending.
- Subtraction uses only the exact repaired cells. Drop empty runs, columns
  and attempts, and remove the keyword when no attempts remain. To fit
  the byte limit, the encoder can fill row gaps, merge runs with like
  masks, widen channel ranges and masks, then cover entire columns.
  Each step can only add pending cells. Even whole columns may fail to
  fit if the metadata is too large, in which case encoding fails.
