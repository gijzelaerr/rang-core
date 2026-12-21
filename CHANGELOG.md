# Changelog

All notable changes to snelkat (PyPI `snelkat`, package and command `snel`).
Up to 0.6.0 it was called rang (PyPI and command `rang-core`, package `rang`);
entries written before the rename of 2026-12-21, those below under Unreleased
included, keep those names. The version is set once, in `pyproject.toml`; the
three `Cargo.toml`s, the documentation and `snel.__version__` follow it, and
`tests/test_w4_5_release.py` checks that they agree. Pushing the tag `v<version>`
builds, tests and publishes that version (`.github/workflows/publish-pypi.yml`);
the release notes are the section of this file for that version.

## Unreleased

### rang is now snelkat

The project, `rang` and `rang-core` are renamed to **snelkat**. In the entries below, read `python/rang` as
`python/snel`, `rang-core` as `snel` and `RANG_*` as `SNEL_*`.

How to switch:

- `pip uninstall rang-core`, then `pip install snelkat`. Uninstall first: both distributions install the `gemclean`
  command. A last `rang-core` 0.7.0 holds only a notice that points here (`tools/rang-core-notice`).
- `import rang` becomes `import snel`; there is no `rang` package any more.
- `rang-core run` becomes `snel run`, and so for every subcommand. `gemclean` keeps its name.
- `RANG_*` environment variables become `SNEL_*`. The old names still work in 0.7.0, with a warning; `SNEL_*` wins when
  both are set. The host lock's variables (`RANG_HEAVY_*`, `RANG_CHECKALL_LOCK*`) keep their names.
- In an MCP client's configuration the command is `snel mcp`.
- The source is at https://github.com/gijzelaerr/snelkat and the documentation at https://pythonic.nl/snelkat/.

What an earlier version wrote is still read (`snel.legacy` is the list); everything new is written under the new name:

- a run directory `<ms>.rang-run` is used, and its run resumed, when `<ms>.snel-run` does not exist; its state, receipts
  and receipt index are read with their old keys. A stage is stale after the switch only if the code or settings changed,
  as with any upgrade;
- the versions `rang_original` of the flags and the weights are the MS's originals: they are restored from, and no
  `snel_original` is saved beside them. An interrupted write-back's `rang-writeback.json` is completed;
- the column keywords `RANG_MODEL_SUBTRACTED` and `RANG_UV_CONTSUB` count as their `SNEL_*` successors, so nothing is
  subtracted twice;
- configurations with `schema: rang-config`, archives, replay inputs (`rang.*`), learned weights with a `rang.learned`
  header, MSv4 stores with `rang_msv2`, and the caches `~/.cache/rang-notebook` and `~/.cache/rang/strategies`.

Unchanged on purpose: configuration values spelled `rang` (solver, mode and frame names), the FITS keywords `RANGGRID`
and `RANGEPS`, the schema `rang.lightcurve`, the binary dump magics, and `OBSERVER` in the simulated Measurement Sets.

An MS that snelkat has written should not go back to rang-core 0.6.0 or older: those do not know `snel_original` or the
`SNEL_*` keywords and would save a second "original" or subtract again.

### Behaviour changes (changes results)

- GeMClean model FITS readers and `rang-core line transfer-model` (`core/src/gemclean/fits.rs`,
  `core/src/gemclean/mask.rs`, `core/src/gemclean/predict.rs`, `rang.line_transfer.model_frequencies`; issue #575):
  `gemclean::fits::read` now refuses integer or unsupported `BITPIX` (accepting `-32` and `-64` only) and checks axis
  bounds before slicing, `read_fits_mask` checks `BITPIX` before computing element byte size or slicing (`BITPIX = 0` no
  longer panics in `chunks_exact(0)`), and `line_transfer.model_frequencies` and `predict::read_model` convert the `FREQ`
  third axis at pixel 1 using `CUNIT3` (Hz when absent, as #559) and `(CRVAL3, CRPIX3, CDELT3)`. GeMClean and WSClean
  model images (`BITPIX = -32` or `-64`, `CUNIT3 = 'Hz'`, `CRPIX3 = 1`) are byte-identical.
- Spectral-line 1-channel, all-`NaN` and zero-RMS cube edge cases (`python/rang/line_imcontsub.py`,
  `python/rang/line_cube.py`, `python/rang/line_stage.py`; issue #577): `line_imcontsub.knot_layout` and `subtract` now
  refuse cubes with fewer than 2 channels (or fewer than `order + 1` channels) with `ImContSubError` instead of raising
  `IndexError`; `line_cube.assemble` now treats all-`NaN` planes as empty consistently across `blank_empty` and the
  restoring-beam check; and `line_stage`'s mask loop stops cleanly without `ZeroDivisionError` when a cube's RMS is
  `0.0` or non-finite. Multi-channel cubes with finite non-zero planes are byte-identical.
- `rang-core line image` on descending-frequency Measurement Sets and 3-D masks (`python/rang/line_image.py`; issue
  #574): empty-channel `CRVAL3` offsets now sort `CHAN_FREQ` ascending to match `gemclean -channel-range`'s channel
  ordering (`core/src/gemclean/spectral.rs`), and `--mask` cubes whose spectral axis runs in descending frequency
  (`FREQ` with `CDELT3 < 0`, or velocity with `CDELT3 > 0`) are reversed along the spectral axis so each mask plane
  matches its true channel frequency. Ascending-frequency Measurement Sets and masks are byte-identical.
- `rang-core run` `line` stage rerun consistency, flag backups and fresh output directory (`python/rang/line_stage.py`,
  `python/rang/line.py`; issue #573): `stage_line` now wipes stale products in `<run>/line/` (`fresh=True`), saves
  `stage_version(ctx, "line")` as `uv_contsub`'s `flag_backup` (restoring it on reruns where `CORRECTED_DATA` has no
  completed `RANG_UV_CONTSUB`), and refuses `--force line` when `CORRECTED_DATA`'s recorded `RANG_MODEL_SUBTRACTED` or
  `RANG_UV_CONTSUB` keywords conflict with the requested `line.subtract_model`, `line.transfer_model` or `line.uvlin`
  settings instead of silently skipping the subtractions on stale `CORRECTED_DATA`. Fresh runs and `--force line`
  reruns with unchanged subtraction settings are byte-identical.
- `rang-core line qa` row selection and `WEIGHT_SPECTRUM` fallback in `line_qa` and `line` (`python/rang/line_qa.py`,
  `python/rang/line_stage.py`, `python/rang/line.py`; issue #572): `line_qa.ms_channel_sums` now excludes
  autocorrelation rows (`ANTENNA1 == ANTENNA2`), filters to `DATA_DESC_ID == data_desc` and to `FIELD_ID == field` when
  `field` is given (passed by `line_stage`), and checks `WEIGHT_SPECTRUM` through `core_pipeline._weight_spectrum_state`
  (#382), as do `line.uv_contsub` and `line.one_pass`. Before, `ms_channel_sums` summed weights and flag counts over
  autocorrelations and other fields in the MS (under-predicting `1 / sqrt(wsum)`), and a declared but unwritten
  `WEIGHT_SPECTRUM` column failed on read instead of falling back to `WEIGHT`. Single-field cross-correlation MSs with a
  written `WEIGHT_SPECTRUM` (or no `WEIGHT_SPECTRUM` column) are byte-identical.
- `rang-core run` `line` stage imaging column without Doppler regridding (`python/rang/line_stage.py`; issue #571):
  the `cube` step now images `CORRECTED_DATA` when present on `image_ms`, falling back to `DATA` when `CORRECTED_DATA`
  is absent (matching `gemclean`'s own default and CARACal 1.2.2's `line` worker). Before, `gemclean_args` hardcoded
  `-data-column DATA`, so runs with `line.doppler.enable: false` imaged raw `DATA` instead of the calibrated and
  continuum-subtracted `CORRECTED_DATA` written by `subtract_model` and `uvlin`. Runs with `line.doppler.enable: true`
  (the default, where `<ms>.mst` holds only `DATA`) are byte-identical.
- GeMClean `-fits-mask` on an all-zero mask plane (`core/src/gemclean/mask.rs`, `core/src/gemclean/cli.rs`; issue
  #570): an all-zero `-fits-mask` is now accepted and cleans zero components (leaving `model` zero and `dirty`,
  `residual` and `image` equal, with `fits_mask_pixels: 0, picks: 0` in `<name>-mask.json`), matching WSClean 3.7 /
  Radler (`external/radler/cpp/radler.cc` `Radler::ReadMask`, `external/radler/cpp/algorithms/generic_clean.cc:70`).
  Before, `read_fits_mask` refused an all-zero mask with `the mask holds no pixel`, causing `line` stage mask
  iterations (`mask_iterations >= 2`) and `rang-core line image --mask` to fail on the first line-free channel. Masks
  with at least one non-zero pixel are byte-identical.
- `uvcontsub_flagger` with `transform_precision: complex64` (issue #548, research/complex64-modulus-548.md): the
  residual modulus is NumPy's complex64 `abs` with FMA, `L * sqrt(fma(r, r, 1))` in float32, as Tricolour runs on
  MeerKAT hosts, instead of libm `hypotf` (they differ on 31 % of values). It is computed with an explicit fused
  multiply-add, so it does not depend on the CPU. On the #185 host read every remaining A1 and S-band cell traced
  to this modulus; the host re-read is not done. The default `float64` mode is unchanged.
- Flagging, `antenna_outliers` on unflagged `NaN` visibilities (issue #186; `core/src/antenna_outliers.rs`): an
  unflagged sample whose real or imaginary part is `NaN` is now left out of the per-(baseline, channel) time median
  (treated as missing, the same rule as `sum_threshold`'s `average_freq` and `uvcontsub_flagger`). Before, `+NaN`
  entered `col` and sorted above `+inf` under `f64::total_cmp`, shifting the median upward when fewer than half the
  unflagged dumps were `NaN`. **Reachable only in custom strategies** that run `antenna_outliers` before
  `flag_nans_zeros` or after `unflag` (or direct Rust calls); every shipped strategy runs `flag_nans_zeros` first and is
  byte-identical.
- `rang-core lightcurve`, model provenance and `--weights ms` (issue #562, after #213 and #382): with a
  `<ms>.rang-run` directory next to the MS, subtracting `MODEL_DATA` is now also refused (exit 2;
  `--allow-stale-model` overrides, `--no-model` subtracts none) when `image` or `selfcal` in `state.json` is `stale`,
  `failed` or `running`, or when `flag`, `calibrate`, `apply`, `selfcal` or `line` finished, failed or started after
  `image` finished. Before, `model_provenance` inspected `done` stages only, so a `stale` or `failed` `image` stage
  reported `status: "unknown"` (skipping #213's refusal) and a failed later stage or finished `line` stage reported a
  false `status: "current"`. With `--weights ms`, `WEIGHT_SPECTRUM` is now checked across sampled rows as `inspect_ms`
  checks it (#382): a declared but unwritten `WEIGHT_SPECTRUM` falls back to `WEIGHT` instead of failing on read, and a
  partially written or wrong-shape column is refused (exit 2). Runs with a current `image` stage and a written
  `WEIGHT_SPECTRUM` (or `--weights unit`, the default) are byte-identical.
- MSv4 stores (issue #555): the flag stage's FLAG writes on a store are now counted, as on a Measurement Set, so a
  flag stage that finishes without restoring anything (its first run on a store where apply already ran) drops the
  later stages' saved flag versions. Before, apply was only marked stale, and its rerun restored the flags saved
  before the flag stage, erasing what flag wrote. Fresh in-order runs and MSv2 runs are byte-identical.
- A forced `apply` rerun (`--force apply`) now starts from the weights its last attempt started from (issue #557),
  as it already did for the flags. Before, only FLAG was put back, so after an attempt with `data.write_weights`,
  `apply.calwt` or `apply.reweight`, a rerun with that option off computed its weights from the last attempt's
  WEIGHT, SIGMA and WEIGHT_SPECTRUM instead of the MS's own. The state records the attempt's `weight_version`:
  `rang_original` (#536) when that is saved by the attempt, else the attempt's own `rang_apply_<time>`, saved before
  its first weight write. The weights a rerun replaces are kept as weight version `rang_rerun_<time>`. First runs,
  and reruns whose last attempt wrote no weight, are byte-identical.
- The exact wgridder (`rang.core_wgridder`, its C entry points; issue #558): a NaN or Inf visibility whose weight or
  mask is 0 is no longer gridded. Before, as in ducc0 0.42.0, the activity test `|vis|^2 * weight * mask != 0` read
  NaN there, the sample was gridded and the whole dirty image became NaN. Results change only where ducc0 returns
  NaN; with finite values in masked and zero-weight slots they are byte-identical. No pipeline path was found to
  reach it (the lightcurve and gemclean readers already zero non-finite cells).
- `rang-core mosaic` and `pbcor` (`rang.mosaic.read_image`, issue #559) read the FREQ axis in its `CUNITn` (Hz when
  absent, the FITS default) at the plane's pixel (CRVAL, CRPIX, CDELT). Before, CRVAL was taken as Hz whatever its
  unit, so an image from another tool with `CUNIT3 = 'GHz'` got a beam at a frequency 10^9 too low. An image with
  more than one channel or Stokes plane is refused with a message naming the file, not a bare `ValueError`.
  GeMClean's and WSClean's images (Hz, one plane, CRPIX 1) are byte-identical.
- `rang-core mosaic --frame galactic` (issue #560): when a galactic pole lies inside a pointing's cutoff disc, the
  output grid is now a SIN projection (`GLON-SIN`/`GLAT-SIN`) that holds the pole. Before, the CAR grid was built
  from the disc's edge points, which miss the pole, and spanned the whole longitude circle: for a pointing at
  b = 89.5 deg, a 365 x 126,010 pixel strip without the pole. Mosaics away from the galactic poles, and every
  `--frame icrs` mosaic (already SIN, which held the celestial pole), are byte-identical.
- `rang-core mosaic` across RA 0h, or across l = 180 deg in `--frame galactic` (issue #545): the output grid was
  centred on the arithmetic midpoint of the edge longitudes, about 180 deg away from the field, so the grid
  spanned half the sky around the wrong centre. Edge longitudes are now taken within 180 deg of the first pointing.
  Mosaics that do not cross the wrap are byte-identical.
- Pre-averaged calibration solves (`calibrate.average_time`, `average_freq`; issue #537, research/zero-weight-537.md):
  an averaged cell whose samples are unflagged but all weigh 0 is no longer flagged; it stays unflagged at weight 0,
  as CASA 6.7.6's gaincal keeps it. Before, zero-weight cross hands (an archive's WEIGHT_SPECTRUM after `split`)
  were flagged and, through the any-correlation cell flag, flagged every G solution. Results change only where such
  cells exist; on a synthetic MS the averaged G now equals CASA's within 4.9e-6.
- `calibrate.xf_calwt` is on by default (issue #458, research/xf-calwt-458.md): every Xf solve weights its cells as
  CASA's `calwt` scales them by the pre-applied tables, as CASA 6.7.6's polcal does. On the UHF held-out run the Xf
  step against CASA on the same tables at 873-877 MHz goes from 24.9° to 0.91° (median 0.005°); on the 3C 286
  simulation the rang-CASA gap goes from 0.054° to 0.012°. Costs: 0.006° further from the noiseless truth and about
  45 % more Xf solve time. Configurations without an Xf term are unchanged. `calibrate.xf_calwt: false` gives the
  0.6 weighting back. A calibrate stage made by 0.6.x is stale under 0.7.0 and runs again.
- `rang-core line transfer-model` (issue #200, gate L-1 row L4): the field's autocorrelation rows of the model
  column are now set to zero, as WSClean 3.7 `-predict` leaves them. Before, an existing MODEL_DATA kept whatever it
  held there (on the ESO137 cut, 1.0 on 27,450 rows, the whole L4 failure; the cross-correlation rows matched
  WSClean to 3.8e-7). Cross-correlation rows and other fields' rows are unchanged; the summary gives
  `autocorrelations_zeroed`.
- `rang-core line regrid` weights (issue #204, gate L-1 row L6): WEIGHT_SPECTRUM now follows CASA 6.7
  mstransform's rule, read with CASA 6.7.6.14 on synthetic MSs: the picked (nearest) or linearly interpolated
  (linear) weight times the output channel width over the input width in the frame at the first row of the row's
  field (the whole MS's first row before the L-1 re-run fix; it differed on multi-field MSs by the fields' factor ratio);
  SIGMA_SPECTRUM 1/sqrt(weight) (-1 at weight 0); WEIGHT and SIGMA the means over unflagged channels. Nearest weights
  were copied and linear weights were the inverse of the propagated variance (about 1.06x CASA on the ESO137 cut);
  `--weights propagated` keeps that rule. DATA and FLAG unchanged. Only `line regrid` and the opt-in `line` stage
  are affected.
- MSv4 stores, FLAG_ROW (issue #193): the stages' readers of a store (`Partition.rows`, `RowSource`, `StoreSource`
  and GeMClean's `ImageSource`) gave FLAG_ROW false always, so on a store written by rang's converter, which keeps the
  MSv2 FLAG_ROW as `MSV2_FLAG_ROW`, a row flagged only by FLAG_ROW was calibrated and imaged as unflagged. They now
  return `MSV2_FLAG_ROW` (bool, `(time, baseline_id)`) as FLAG_ROW, as the MSv2 path reads FLAG_ROW; a store without
  it (xradio's, xarray-ms's) reads false as before. **Results change only on rang-converted stores with row flags.**
  The flag stage's own kernel reads FLAG alone on both paths, so its flags are unchanged. Tests: the converted m05 set
  with every fifth row flagged gives the MSv2 rows' FLAG_ROW through every reader; a store with the variable on one
  partition only. Gain-hash and output-hash references unchanged (they run on MSv2).
- `run.stages` defaults to `[flag, calibrate, apply, image]` (issue #362, owner decision 2026-12-14): a
  configuration without `run.stages` no longer self-calibrates; add `selfcal` to `run.stages` for it. The first run
  gives the 1GC image in minutes (selfcal was 1 h 43 min of the showcase's 2 h). Configurations that name
  `run.stages` and their stage hashes are unchanged.

- `rang-core lightcurve`, phase factor by recurrence (issue #482, item 3; Antigravity's audit): the DFT took a sin
  and a cos for every row, channel and position. It now takes them at the first channel of every 64 (the old
  expression, bit for bit) and steps across the segment with one complex product per channel, as the component
  predictor does; a segment whose channels are not evenly spaced is evaluated as before. Terms are added in the old
  order, so results stay independent of the thread count. **`flux_jy` in `lightcurve.csv`, `dynspec.csv` and
  `lightcurve.json` changes in the last digits**: within 1e-9 of the weighted mean visibility amplitude by the
  tolerance written before the code, measured at most 6.3e-15 of it (1.6e-15 Jy at a mean amplitude of 0.50 Jy; 225
  intervals, 32 positions, 16 channel groups of real UHF data). Weight sums, sample counts, `outside_grid` and
  snapshot FITS are byte-identical. `RANG_LIGHTCURVE_METHOD=direct` gives the old kernel and the old bytes. On the
  dev-img-3k cut (`--channels-out 16`, 32 positions, 10 threads; cut timings on nash, shared host, medians of 3 + 3
  interleaved runs): wall 66.6 -> 34.4 s without snapshots (DFT 41.9 -> 10.0 s) and 124.6 -> 92.9 s with 15
  snapshots (DFT 36.3 -> 4.8 s); peak RSS unchanged. The error does not grow with the chain length (16 to 1,024
  channels per seed: the same 5e-13 in the phase factor, set by the phase argument), so the 64 channels stand.
  **The output-hash gate's lightcurve case changes on both platforms (3 of 11 items: the two CSVs and
  `lightcurve.json`); its references are recorded again** (owner, 2026-12-14; `--add` on glacier and nash after
  the seven other cases matched, which are unchanged). `research/results/lc-phasor-482/README.md`, section 5.
- GeMClean, non-finite inputs (issue #381): a selected row whose UVW is NaN or infinite is flagged (FLAG_ROW, its
  weights 0 and its uvw 0, so no NaN reaches the gridders' w range or lands in a uv cell), and an unflagged
  WEIGHT_SPECTRUM or WEIGHT value that is NaN or infinite weighs 0 (its cell flagged). Before, a NaN XX weight gave a
  NaN Stokes I weight, a NaN or infinite YY weight was hidden by the min of the two hands and the XX weight used, and
  a NaN UVW went to the gridders. Non-finite DATA was already weighted 0, as WSClean's `ExtractWeights`; WSClean
  checks neither weights nor UVW, so this is rang's own rule. Every read path (in memory, `-reorder`, several
  polarisations) counts the rows and cells and prints `warning: <ms>: N rows with non-finite UVW flagged, ...`.
  **Images change only for data with non-finite UVW or weights.** Negative weights are not touched. Gain-hash and
  output-hash references unchanged (`research/ingest-numerics-381-382.md`).
- `inspect_ms` and every command, WEIGHT_SPECTRUM (issue #382): the column was judged on row 0 alone, so one written on
  every row but the first counted as absent (WEIGHT read, the spectrum dropped without a word) and one written on
  row 0 only as present. Row 0, the first and last row of each data description and 16 rows spread over the MS are
  read: all of the DATA shape, the column is used; none written, WEIGHT is read as before (WSClean's
  `isDefined(0)` fallback, task W6); a mix, or a cell of another shape, is refused with the rows named. GeMClean
  run alone keeps WSClean's row-0 rule. Gain-hash and output-hash references unchanged.
- Selfcal, a round whose model is empty (issue #502, after #427): when every model image of round k's image is
  all zero (gemclean found no clean component), the round's solve is skipped instead of fitting the data to a zero
  model, a warning is logged (`rang-core: warning: selfcal: field F: round k: ...`) and listed in the selfcal
  summary's `warnings`, and the round's record says `skipped: "empty model"` with `gains_from` (the last solved
  round, or `"unit"`), `solve` and `store` null (no `gains.qc`). The round still applies: the last solved round's
  gains again, or unit gains when none solved, so the output column and the next image are as that round left them.
  As with gemclean's stop, the rounds go on rather than the stage failing. **Outputs change only for runs with an
  empty selfcal model**: a first empty round applies unit gains, as the old zero-model solve returned; an empty later round now keeps the earlier round's correction instead of applying unit
  gains. Gain-hash and output-hash references unchanged (`research/cal-fixes-427-431.md`).
- Calibrate, DD facet solves and solution SNR (issue #501, after #427): `solve_dd`'s `diag_complex` determinant limit
  and its `phase` CG threshold (`r^T r < 1e-30`) are relative to the gain's scale when that is below 1 (`1e-6 s^2`,
  `1e-30 s^2`, `s` the largest `w |m_d|^2` of the gain's cells for its direction), as #427 made `diag`'s; very small
  weights left every DD gain at 1, and a power-of-two weight scale now gives the unit-weight DD solution bit for bit.
  **DD solutions change only for gains with `s` below 1** whose determinant or CG residual fell below the old
  absolute limit. `solution_statistics` (CASA's SNR for G, B and `ap` solves) gives a live hand with a zero Hessian
  (no model on any of its baselines) SNR 0 and error 0, as CASA (`solveGradHess` sets it not OK, `formSolveSNR`),
  instead of 9999999, and leaves it out of `nParOK`; with `minsnr` such a hand is now flagged, as in CASA. The DI
  `phase` CG threshold is unchanged (its scale test already passed). Gain-hash and output-hash references unchanged
  (`research/cal-limits-501.md`).
- Calibrate, G, B and selfcal `ap` solves (issue #427): the `diag_complex` kernel's determinant limit (QuartiCal's
  absolute `det(J^H J) < 1e-6`, no update below it) is relative to the gain's scale when that is below 1
  (`1e-6 * s^2`, `s` the largest `w |m|^2` of the gain's cells), so very small weights (LOFAR's raw 2.3e-12) and faint
  models solve as unit-scale data do, as CASA's solver does (no absolute limit, `VisCalSolver2::solveGradHess`); they
  used to return unit gains, unflagged. A power-of-two weight scale now gives the unit-weight solution bit for bit.
  **Solutions change only for gains whose largest `w |m|^2` is below 1 and whose determinant was below 1e-6**; at a
  scale of 1 or more the comparison is QuartiCal's. Gain-hash and output-hash references unchanged. `solve_dd` (DD
  facets): issue #501 above (`research/cal-fixes-427-431.md`).
- Calibrate, KCROSS table (issue #474): the `SNR` column is 0, as CASA writes it, instead of `|delay| / err` (near
  0 for a small, well-determined cross-hand delay, which misled QA plots and any `minsnr`-style reading).
  `KcrossJones` inherits `KJones::useGenericSolveOne() == false`, so CASA's self-solve branch never calls
  `formSolveSNR` and the zeroed SNR array is written, as O-CASA measured for K (`research/c2b-delay.md`) and
  `rang.cal_delay` already writes. **The Kcross table's SNR bytes change**; delays (`FPARAM`), `PARAMERR` (rang's
  delay error), flags and every applied output are unchanged, since nothing reads a Kcross SNR. The issue's
  alternative, a coherent cross-hand detection SNR, was not taken: it would differ from CASA. No gate reference
  moved (the output-hash gate's A1 small configuration has no polcal terms; the gain-hash gate solves no KCROSS); dev
  fixtures with polcal will differ in the Kcross SNR column only.
- Calibrate summary (issue #473): `calibrate/summary.json` gains a top-level `fluxscale` (one key per F term, the
  step's record), so the gate reports' `rang_fluxscale`, which read top-level keys only, is no longer empty. Each
  field's record now has `spectral_index` null unless the fit had order 1 or more (one valid window, or two with
  `fitorder` 2, used to report CASA's pre-filled 0.0 as an index), the fitted values null when no window gave a flux
  density, `fitted_flux_err_jy` the window's `fluxdErr` with one valid window (was 0.0), and new `fit_order`,
  `valid_windows`, `per_window_flux_err_jy` and `per_window_num_sol`. The fluxscale record (CASA's return dictionary)
  and the F table are unchanged.
- Calibrate and selfcal time averaging (issue #468): the weighted sums of `calibrate.average_time` and
  `selfcal.average_time` add each source row to its averaged row's running sum in turn, instead of reducing each read
  block's rows pairwise first. Results no longer depend on `data.memory_limit_gb` (which sets the read block): dev-cal
  at 2.4 GiB now equals the default byte for byte, apart from the limit's echo in `summary.json`. **Results change at
  rounding level wherever `average_time` is on**: on dev-cal against main 564d0cc0, B differs in 3 CPARAM cells (relative
  1.9e-9) and 7 PARAMERR and SNR cells (1.2e-7, 1.5e-7), Df in 3 CPARAM cells (9.2e-9), Kcross `err_ns` in its last
  digits, and CORRECTED_DATA in 2,588 of 2.3e9 cells (1.1e-7); every other table is unchanged. Calibrate wall time is
  unchanged within noise (cut timings on nash). No gate reference moved (the gates do not average). The determinism
  matrix gains an averaged arm (`base --average`, labels `-mG` and `-avg`; `research/determinism-matrix.md` section 8,
  `research/results/avg-determinism/README.md`).
- Selfcal (issue #436, owner decision 2026-12-10): CARACal's madmax is on by default for CARACal's Fslope selfcal.
  `selfcal.solver_flags.mode` takes a new default, `auto`: QuartiCal 0.2.7's `mad_flags` pass after each Sd solve
  (`quartical`) when every `selfcal.terms` entry is Sd, and no pass otherwise. **Results change for every selfcal
  whose terms are all Sd** and that did not set the key: the pass adds flags (0.26 % of the cells on #65's cut) before
  each apply, so the later images, solves and FLAG change; the selfcal stage hash of such a configuration changes, so
  a resumed run redoes selfcal. Nothing changes for the default terms (Sp, Sa), for mixes of Sd with Sp or Sa (not
  measured, so not switched on) or with an explicit `mode`; their stage hashes are as before. `solver_flags: {mode:
  off}` turns the pass off and gives 0.6.0's results and stage hash. Evidence: with the pass and `-padding 1.3`,
  rang's selfcal gives CARACal's final image on #65's cut (`research/flux-gap-65-repeat.md`: matched, Q3 1.0001, Q2
  0.9997, Q1 1.0002; flags Jaccard 0.992 against QuartiCal, `research/selfcal-madflags.md`). No gated reference
  moved: the output-hash gate (A1 small, one Sp round), the gain-hash gate and the dev fixtures (Sp, Sa) run no Sd
  selfcal. The selfcal summary gains `solver_flags` (the pass as run, and the configured mode) when the pass runs.

### Changes

- Xf `branch: continuous` records every channel it moves (`python/rang/cal_pol.py`; issue #598): `branch_jumps` and
  the `XfBranchJump` warning were built from the moved channels with Xf SNR at least 3 only, so in a noisy transition
  they stopped short of the move (UHF 1696384274: 168 channels to 668.84 MHz reported, the move ran to about 682 MHz).
  Under `continuous` each `branch_jumps` run now covers all moved channels and gains `low_snr` (how many are below
  SNR 3) and `low_snr_channels` (their `[first, last]` runs); the warning gives each interval's whole span and the
  low-SNR count. Xf solutions are byte-identical; `branch: casa`'s record and warning are unchanged.
- `rang-core lightcurve --field` follows CASA MSSelection (issue #588; probe in 938f828e for #585): a digit string is a
  FIELD_ID first and a name only when no such ID exists; `"NAME"` in double quotes is a name only; a name on several
  FIELD rows is refused. `light_curves` now checks `candidate_sigma` (positive, finite, needs the snapshots), `size`,
  `scale_arcsec`, `interval_steps` and `--channels-out` before it reads the MS.
- `flagdata mode=shadow` follows CASA's FlagAgentShadow where fields share a TIME (issue #579): each (observation,
  array, scan, field, data description) group of selected rows is read on its own, as CASA's flagdata iterator buffers
  it, so a pair's UVW comes only from that group's rows and missing pairs use that group's field direction. Before,
  the first row's field at a TIME and every row at that TIME, selected or not, were used. Unchanged where each TIME has
  one field and the selection takes whole TIMEs (byte-identical to before in the test).
- `rang-core listobs` (issue #590): reads spectral windows with different NUM_CHAN and POLARIZATION rows with different
  NUM_CORR (a variable-shape column is read row by row; before, the whole-column read raised); refuses an undefined
  FIELD/PHASE_DIR cell, a DATA_DESC_ID without a DATA_DESCRIPTION row and a POLARIZATION_ID without a row by name;
  WGS84 latitude and height use forms without p / cos(lat), which was 0/0 on the polar axis (NaN at x = y = 0, wrong
  height near it). Elsewhere positions move by at most 1 ulp in latitude and 3 nm in height.
- selfcal and `refant: auto` argument checks (issue #593): `freqint` refuses `true`/`false` and fractional values (was 1
  channel, all channels, or truncated); `gain_clip` refuses a reversed pair (flagged every solution) and non-finite
  bounds (clipped nothing); `minuvw_m` refuses negative and non-finite values (was silently no cut); `refant` refuses
  booleans, lists and unknown names with a message; an empty ANTENNA table gives `NoReferenceAntenna`, not IndexError.
- `rang-core formats` (issue #594): `convert` of a QuartiCal store joins every partition of its first term in time
  (it read partition 0 only, so one scan) and writes `gain_flags` as H5parm weight 0 (flagged solutions were weight 1);
  partitions on other frequencies or antennas, or sharing a time, are refused. `h5parm.write` refuses antenna names over
  16 bytes and source names over 128 (they were truncated) and removes the file it created when a write fails. Sky
  lists (Tigger lsm, WSClean) refuse a spectral index whose freq0 is not positive and finite, and negative or
  non-finite Gaussian axes.
- `flagdata` `clip` on a calibration table's `FPARAM` (K, KCROSS and other float tables) and `SNR` (issue #584), as
  CASA: these float columns are clipped on their real value (CASA turns `ABS_` and other complex operators into
  `REAL_`), `CPARAM` on amplitude. Read from casatools' FlagCalTableHandler.cc and FlagAgentBase.cc. `tfcrop` and
  `rflag` on calibration tables stay refused.
- gaincal, delay (K), bandpass, polcal and selfcal read an absent or unwritten `WEIGHT_SPECTRUM` / `SIGMA_SPECTRUM` as
  `WEIGHT` / `SIGMA` and refuse a partly written one (issue #592; `core_writeback.solve_column`, the CASA 6.7.6.14 rule
  probed for #585). Before, the direct APIs failed on an MS without `WEIGHT_SPECTRUM`, and every solve failed on a
  declared but unwritten spectrum column. MSs whose spectrum columns are written are unchanged.
- Rayon in-place `cal_model_divided` kernel (issue #569, `rang.cal_gain.model_divided`, `core/src/cal/model_divided.rs`,
  `research/results/model-divided-569/README.md`): `cal_gain.model_divided` (`calibrate.casa_phase_weights`) now divides
  parallel hands `0` and `3` in place on the copied C-contiguous output buffers via `rang._core.cal_model_divided`
  (16,384-cell Rayon blocks with runtime AVX2 dispatch and NumPy's `CDOUBLE_divide` `f64` Smith arithmetic, no FMA)
  instead of looping in Python over 4-row slices and dispatching 28 strided NumPy operations per slice (`4.9x` faster
  end-to-end on `(2016, 4096, 4)` and `(4032, 1024, 4)` small cuts on `glacier`, `18x` faster in-place). Outputs are
  byte-identical across thread counts.
- `rang-core line regrid` and `line doppler-factors` per-dump Doppler deduplication and 1-D channel gathers
  (`rang.line_fit`, `rang.line_regrid`; `research/results/line-regrid-dedup/README.md`): `nearest_picks` and
  `linear_picks` evaluate unique Doppler factors once per dump instead of per baseline row, `regrid` applies `(1, nout)`
  specs over constant-factor baseline runs via `np.take(..., axis=1)` instead of 3-D `np.take_along_axis` and flushes
  the output MS once at the end of the chunk loop, and `write_doppler_factors` reuses `row_factors` in `common_grid`
  instead of computing astrometric Doppler factors twice (`1.36x-1.38x` faster end-to-end MS regrid on a `4,536 x 1,024`
  cut on `glacier`). All output MS columns and sidecars are byte-identical.
- `calmodels.set_model` deferred `MODEL_DATA` initialisation and full-chunk read elision (`rang.calmodels`;
  `research/results/setjy-deferred/README.md`): `set_model` (`rang-core setjy` and `calibrate.model.source` `setjy`,
  `manual`, `lsm`) now initialises unity-default model columns (`MODEL_DATA` and custom model columns) with
  `WriteBack.ensure_column(..., init="deferred")`, writing each chunk once without reading `MODEL_DATA` back from disk
  (`1.50x` faster on an `8,192 x 1,024` fresh-column cut on `glacier`), and skips reading existing model columns on
  chunks whose rows are all selected. Written columns, receipts, and write-back journals are byte-identical.
- `rang-core split` and core MS reader `StandardStMan` / `IncrementalStMan`
  `read_rows` (`core/src/ms.rs`, `rang.split`;
  `research/results/split-speed/README.md`): `Table::read_rows` now batches all
  `(start, count)` runs into `Ssm::read_runs` and `Ism::read_runs` with a single
  data-file open per call, a 64-entry bucket (and ISM interval) cache, upfront
  output reservation, and lazy `StringBuckets` opening on `SsmKind::Direct`
  (eliminating two file opens per row on non-ascending `UVW`/`WEIGHT`/`SIGMA`
  reads); `split._block` reads contiguous slabs via `getcol` and gapped
  non-ascending selections in sorted ascending order so `TiledStMan` stays on
  `read_ascending`, and `split._weights` avoids copying 2-D `WEIGHT` broadcasts
  to 3-D `float64`. `split.plan` semantics and all output MS bytes are
  unchanged (`4.74x`–`5.25x` faster end-to-end time+channel-averaging `split`
  and `458x` faster non-ascending SSM/ISM `getcol_rows` on a `4,872`-row x
  `1,024`-channel cut on `glacier`).
- Pipeline row grouping and post-flag `FLAG` hashing (`rang.core_pipeline`;
  `research/results/pipeline-groups-speed/README.md`): `_groups` now collapses
  contiguous `(FIELD_ID, DATA_DESC_ID, SCAN_NUMBER)` runs in one vectorised pass
  (falling back to stable `np.lexsort` + boundary cuts on high-run-count inputs)
  instead of `np.unique(..., axis=0, return_inverse=True)` followed by `G`
  linear `rows[inverse == i]` scans (`1067.2 -> 8.6 ms`, `124x` on `1.44M` rows
  across `60` scans on `glacier`), and `stage_flag`, `_store_flags` and
  `_solve_term` hash C-contiguous `FLAG` and `gains` buffers via zero-copy
  `memoryview` and `np.count_nonzero` without `tobytes()` or 3-D `part[~sel]`
  copies (`135.3 -> 56.7 ms`, `2.39x` per `128 MiB` `FLAG` slab). All group
  arrays, SHA-256 digests and stage summaries are byte-identical.
- Pipeline configuration, stage-hash and preflight checks (`rang.core_config`, `rang.core_pipeline`; issue #576):
  `stage_hash(..., "line")` now strips the nested `line.doppler.one_pass` key when it is `False` (as `#221` intended
  and `#547` did for `line.mask.boxcar_f64`); `_selfcal_errors` checks `selfcal.cleanmask_shallow` (#551) for list
  length (`<= rounds + 1`) and non-negative entries; `_mask_keys(config, ["selfcal"])` includes `image.fits_mask` when
  `selfcal.cleanmask_method` is empty so `rang-core config check --stage selfcal` and `selfcal` preflight refuse a
  missing fallback mask before running; and `line` validation checks `line.restfreq`, `line.doppler.one_pass`,
  `line.doppler.changrid` and `line.transfer_model.channels_out` without an MS, resolves `line.field` to a single field
  in `preflight`, and tracks `line.transfer_model.name` continuum model FITS images as required input files and
  `stage_inputs` digests (#274). Valid configurations' stage outputs are unchanged.
- GeMClean FITS/model I/O and `line_transfer.zero_autocorrelations`
  (`core/src/gemclean/fits.rs`, `core/src/gemclean/predict.rs`,
  `rang.line_transfer`; `research/results/gemclean-fits-speed/README.md`):
  `fits::gridder_to_fits` now transposes in `32 x 32` cache tiles (`103.7 -> 77.9 ms`,
  `1.33x` on `4096^2` `f64` on `glacier`), `fits::write` reserves the padded
  payload upfront and hoists the `BITPIX` branch (`80.9 -> 67.5 ms`, `1.20x` on
  `4096^2` `BITPIX -32`), `predict::write_model_column_with` writes directly into
  a reused byte buffer or `ColumnData.bytes` in place without allocating two
  extra 64 MiB `complex_of`/`complex_bytes` buffers per chunk, and
  `line_transfer.zero_autocorrelations` checks only the field's autocorrelation
  rows via `getcol_rows` first, skipping `WriteBack` and 64 MiB cross-correlation
  reads when autocorrelations are already zero (`150.1 -> 12.2 ms`, `12.3x` on an
  `8,320`-row 64-antenna MeerKAT cut). All outputs are byte-identical.
- Spectral-line FITS cube streaming (`python/rang/line_cube.py`, `python/rang/line_stage.py`,
  `python/rang/line_qa.py`; `research/results/line-cube-stream/README.md`): `line_cube.assemble`,
  `line_stage.cube_rms` and `line_qa.channel_qa` now stream channel planes instead of holding whole cubes in memory
  (`3x` cube in `assemble`, up to `6x` in float64 `cube_rms`, `2x` in float64 `channel_qa`), keeping peak memory
  proportional to one plane while producing byte-identical FITS cubes, JSON records and float64 RMS values.
- `calibrate` pre-packed `cal_apply` tables, 2-D `SIGMA` `calwt` scaling, and
  fused `seen` time-averaging accumulation (`rang.cal_gain`, `rang.cal_pol`,
  `rang.cal_chunks`, `core/src/cal/average.rs`;
  `research/results/calib-prepack/README.md`): `_Field` and `_PolField` now
  pre-pack lower and upper `cal_apply` table arrays once per field solve
  instead of re-converting table column lists and re-stacking `CPARAM`/`FPARAM`
  and `FLAG` on every read block and channel chunk, scale 2-D per-row `SIGMA`
  weights by `calwt` / `solve_calwt` before copying over channels once with
  `over_channels`, and track `#537`'s unflagged-sample `seen` mask inside
  `rang._core.cal_average_accumulate`'s per-target Rayon pass instead of a
  separate single-threaded `np.logical_or.at` pass per block. All solved tables
  and pipeline outputs are byte-identical.
- Runtime AVX2 dispatch in distributable x86-64 wheels (issue #552, `research/results/wheel-avx2-552/README.md`):
  distributable wheels compile at the SSE2 baseline (`-C target-cpu=x86-64`), so hot calibration, multiscale CLEAN
  and MeasurementSet writer loops that lacked runtime feature dispatch ran as SSE2 even on AVX2/AVX-512 hosts.
  `cal::apply`, `cal::diag`, `cal::delay_offset`, `cal::crosshand`, `gemclean::multiscale` and `ms_write` now select
  `#[target_feature(enable = "avx2")]` wrappers at run time via `is_x86_feature_detected!("avx2")` (cached per process,
  with no FMA contraction so every IEEE-754 product and sum rounds identically to SSE2, and explicit 256-bit byte-swap
  and boolean bit-packing intrinsics in `ms_write`) and report their levels in `rang._core.simd_dispatch()`. Outputs
  are byte-identical across SSE2 and AVX2.
- SIGPROC filterbank reader (`rang.filterbank`, `core/src/filterbank.rs`; issue #563): header sample-size, file-offset,
  and read-buffer arithmetic now uses checked `u64` / `usize` operations (`Header::checked_bytes_per_sample`,
  multiplying by `nbits / 8` so valid large dimensions do not overflow `u64` early), returning an error (`ValueError`
  in Python) instead of overflowing or dividing by zero on malformed headers; `unpack` also refuses trailing
  non-multiple bytes for 16- and 32-bit inputs. Valid filterbank files are byte-identical.
- Flagging, `antenna_outliers` (issue #186; `core/src/antenna_outliers.rs`): parallelised across cross baselines,
  channels and antennas with Rayon, tiled channel sweeps (`32` channels) so time rows stream sequentially in L1/L2
  cache, avoided `libm::hypot` where `im == 0.0` (`core_flag` polarised-intensity windows), and transposed `r` to
  `[nchan, ncross]` so per-channel baseline medians and per-antenna `z` medians read contiguous slices. Flags are
  byte-identical.
- Flagging and `calibrate.solver_flags` Python overhead and MS I/O (issue #564; `rang.core_flag`,
  `rang.solver_flags`): `core_flag.flag_rows` now obtains `baseline_index` from `np.unique(..., return_inverse=True)`
  instead of a per-row Python tuple dictionary and caches the shipped `.staticmask` arrays across calls;
  `solver_flags.flag_pass` now reads the field's MS columns in one sequential `block_rows` sweep (passing per-row
  `time_bin` indices to `flag_residual_diag`) and writes added flags across all intervals in one `WriteBack` session.
  Outputs are byte-identical (`research/results/flag-rows-564/README.md`).
- `rang-core lightcurve` slab reads and direct wgridding (issue #565,
  `research/results/lightcurve-read-565/README.md`): consecutive intervals on
  `DATA_DESC_ID` 0 are read in bounded contiguous `getcol` slabs (~64 MB of
  `DATA` per slab, bridging autocorrelation gaps up to 256 rows) with
  cross-correlations selected in memory instead of six scattered `getcol_rows`
  calls per interval, and `snapshot(..., gridder="wgrid")` passes `complex64`
  visibilities and `float32` weights straight to the double-precision wgridder
  without allocating `complex128`/`float64` copies (~198 MB per MeerKAT dump).
  Snapshot images, light curves, dynamic spectra and candidate lists are
  bit-identical.
- `applycal` cached compact tables and `apply_complex` deferred column writes
  (issue #566, `research/results/applycal-566/README.md`): `ApplyContext`
  caches compact `(table, spw, table_field)` slices, packed kernel term arrays
  and single-slot `B` per-antenna weight scales across chunks instead of
  re-converting column lists and re-stacking `CPARAM`/`FPARAM` and `FLAG` on
  every chunk in `_correct` and `_weight_scale`; `apply_complex` defers
  new-column initialisation (`init="deferred"`, as #85) so selected chunks are
  written once instead of twice and chunks with no selected rows are skipped
  when the output column already exists. All output columns and summaries are
  byte-identical.
- `apply.target_flag.strategy` (issue #553) is now checked by `rang-core config check` and before a run starts, as
  `flag.strategy` is: a missing file or a strategy that does not parse is refused before flag and calibrate run, not
  when apply starts. The apply stage records the file's digest, so an edit after a finished apply is refused as a
  changed input until `--force apply`. A finished stage whose recorded inputs lack a file that is now tracked adopts
  the file as it is now. Outputs are unchanged.
- Selfcal FITS masks given by a `{field}` template in `selfcal.cleanmask_method` (issue #554) are now stage inputs,
  one per field selfcal images, with `{field}` filled in by its name as the stage does. An edit to one after a
  finished selfcal is refused as a changed input until `--force selfcal`, and a missing one is refused before the
  run starts (and by `rang-core config check` with `--ms`), not when gemclean reaches it. Outputs are unchanged.
- Run state (issue #556): a stage that fails now marks the later finished stages `stale`, as a success already did,
  and drops their saved flag version when the failed attempt put earlier flags back or wrote FLAG. Before, they
  stayed `done`, so a standalone `rang-core image` (or another later stage) skipped after a failed `flag --force`, and
  a later forced stage could restore flags saved before the failed stage changed them. `rang-core run` already
  recovered (the failed stage reruns first). Outputs of runs whose stages succeed are byte-identical.
- `rang-core mosaic` (issue #561) now warns when the inputs' restoring-beam areas (BMAJ x BMIN) differ by more than
  5 %: on stderr, as `warnings` in the command's JSON record, as a `MosaicWarning` from `rang.mosaic.mosaic` and as a
  COMMENT card in the mosaic's header. The inputs are still combined at their own resolutions with the widest beam
  in the header, so integrated flux densities on such a mosaic are biased by up to the ratio of beam areas; a
  common-beam convolution is #140. Mosaics of equal beams are byte-identical.
- `cal_selfcal.apply` zero-copy chunk views and single-band flag broadcast
  (issue #567, `research/results/selfcal-apply-567/README.md`): chunks whose
  rows are all selected use `slice(None)` views instead of 1-D fancy-index
  copies and skip copying `got` onto itself (`out[sel] = got`), and
  `write_output=False` (`selfcal.apply_in_imager`) broadcasts a 1-D per-row
  bad-gain lookup across channels when `nfreq == 1` (`Sp`/`Sa` full-band).
  All output columns and summaries are byte-identical.
- gemclean `-radler-residual` (issue #541, research/dual-gap-541.md), off by default, for comparisons with WSClean: in
  `dual` mode the continued loop inside the automatic mask starts from WSClean 3.7's approximate residual (the minor
  loop's model convolved with the image-sized PSF, circularly on a 1.1x grid) instead of the exact one. This was the
  cause of the remaining dual-mode gap: with `-fast-subminor` and this option GeMClean matches WSClean 3.7 `dual` to
  0-3 pixels of model support and in major cycles on simulated fields. Without it outputs are byte-identical.
- gemclean `-major-iteration-mode single` and `-fast-subminor` (issue #541, research/major-single-541.md). Both
  options are off by default, and the outputs are byte-identical when they are off.
  - `single` is radler's `kNormal`, WSClean 3.6's behaviour: no continued minor loop inside the automatic mask.
  - `-fast-subminor` is radler's sub-minor loop for Högbom, plain and joined. Each minor loop picks among the
    pixels above its first threshold at its start, takes the argmax there, and updates with the image-sized
    PSF. GeMClean's default loop is WSClean's `-no-fast-subminor`.
  - With both options, on simulated fields, GeMClean matches WSClean 3.7 `single` in model flux (0.000 %),
    per-point flux (±0.005 %) and model support (0-1 pixels).
  - Not measured on real data (#430 R0 is a host run).
- `line imcontsub` evaluates only the B-spline functions that are non-zero at each channel (issue #547,
  research/line-precision-547.md): same output bytes, about 30 % faster at 13 knots and up to 14x faster in the basis at
  150. New opt-in `line mask --boxcar-f64` (config `line.mask.boxcar_f64`, off by default): the smoothing boxcars keep
  float64 running sums, exact to the float32 ulp where the float32 path drifts up to 142 ulps over 32,768 channels.
- Spectral-line memory (issue #547, research/line-memory-547.md): `line imcontsub` fits and writes the cube in
  pixel blocks instead of holding float64 copies of it (peak 2075 to 816 MiB on a 128 MiB float32 cube), and
  `line mask`'s spectral boxcar transposes at most 64 MiB of pixels at a time instead of a copy of the whole cube.
  Output bytes are unchanged.
- Calibrate, `calwt` weight scaling (issue #543): `_PolField.calwt_factor` (`calibrate.xf_calwt`, on by default since
  #458) and `solve_calwt` (`_Field` and `_PolField`, `calibrate.{k,g,gpol,kcross,df}_calwt`) now evaluate the
  per-(unique `TIME`, antenna, hand) weight factors once per field solve instead of once per read block and channel
  chunk (`180 -> 1` full-band `cal_apply` / `calwt_scale` calls on a time-averaged channel-chunked `Xf` or `Df` solve,
  `34 -> 1` on channel-chunked `Xf`, `40 -> 1` on averaged `G`, `K` and `KCROSS`). Prepared arrays and written
  calibration tables are byte-identical (`tests/test_calwt_memo_543.py`; gain-hash and output-hash references
  unchanged; `research/results/xf-calwt-memo-543/README.md`).
- Flagging, `sum_threshold` kernel tiling, fused flag convolution, scratch pooling, and `background_2d` skip (issue
  #179, causes C and D): `core/src/sumthreshold.rs` tiles `box_gaussian_filter` and `sum_threshold` in 16-lane slabs
  (`STEP = 16`, `LANE_GROUP = 16`) so every box-filter tile hits `box_filter_axis0_fixed::<1..=16>` in registers,
  fuses `sum_threshold_axis0`'s window-average evaluation with both `convolve_flags` passes via per-column `u32`
  countdowns (eliminating `avg` and two `u32` prefix arrays per window), skips `background_2d`'s post-loop 2-D
  Gaussian filter whenever the `extend_factor == 1` pass adds no new flags, and pools every per-baseline buffer in the
  per-worker `Scratch` struct (zero heap allocations after the first baseline per worker). Flags are byte-identical
  (tested bit-for-bit against the unfused, unskipped, unpooled reference; gain-hash and output-hash references
  unchanged; `research/results/sumthreshold-179/README.md`).

- Flagging, `sum_threshold` frequency windows below `average_freq` (issue #549): `core_flag.encode_steps` and
  `rang-core config check` now refuse a `sum_threshold` step whose `average_freq` is not an integer `>= 1`, whose
  `windows_time` or `windows_freq` has an entry `< 1`, or whose `windows_freq` (which counts pre-averaged channels, as in
  Tricolour 0.2.1 where `w < average_freq` divides by zero; AOFlagger's `downsample` + `sumthreshold` runs windows
  `>= 1` in averaged bins) has an entry below `average_freq` that would truncate to `0` averaged bins. Direct Rust calls
  to `sum_threshold_flagger` and `sum_threshold` drop windows outside `1..=len` instead of underflowing `usize` in
  `convolve_flags`. Shipped and valid strategies are byte-identical (`core/src/sumthreshold.rs`,
  `tests/test_sumthreshold_window_549.py`; gain-hash and output-hash references unchanged;
  `research/results/sumthreshold-window-549/README.md`).

- Flagging, `sum_threshold` and `uvcontsub_flagger` (issue #544): `core/src/sumthreshold.rs` computes visibility
  magnitudes `|V|` once per window (shared across major iterations and across every `sum_threshold` step of a
  strategy, using exact `|re|` where `im == 0.0` and skipping the `weight = 1` division when `average_freq == 1`) and
  builds `uvcontsub_flagger`'s DFT twiddle table once per call instead of once per baseline and cycle. Output and
  per-step flags are byte-identical (`core/src/sumthreshold.rs` reference tests; gain-hash and output-hash references
  unchanged; `research/results/sumthreshold-544/README.md`).
- MSv4 `RowSource.getcol_rows` and `run_flag`/`_write_flags` (issue #550): `RowSource.getcol_rows` selects
  `baseline_id` (`slice(b0, b1)` when contiguous, sorted unique baseline indices when sparse) and `frequency` inside
  `DataArray.isel` before `.values` instead of materialising every baseline and channel of `[t0, t1)` first, and
  `run_flag`/`_write_flags` assemble and hash one contiguous `(nrow, nchan, ncorr)` `bool` array instead of a per-row
  Python `dict` and three per-row Python loops. Outputs, store bytes and `flag_sha256` are byte-identical
  (`tests/test_msv4_isel_550.py`; gain-hash and output-hash references unchanged;
  `research/results/msv4-isel-550/README.md`).

- `rang-core run` can flag at native resolution, average, then calibrate (#399 follow-on,
  research/flag-then-average-399.md): a new config section `average` (`chanbin`, `timebin`, `out`; off by default)
  runs flag on the given MS, writes the averaged MS with `split`, and runs the later stages on it, equal byte for
  byte to the flag, split, run recipe by hand. `run --force average` rewrites it; `config from-caracal` maps a
  `transform` that averages before the first `flag` worker to `average`.
- Shallow clean before a breizorro mask (issue #551, research/shallow-mask-551.md), off by default: gemclean
  `-fits-mask-after-auto` (with `-fits-mask` and `-auto-mask`/`-abs-auto-mask`) cleans without the FITS mask to the
  auto-mask threshold, then inside the automatic mask OR the FITS mask (Högbom, `-join-polarizations`,
  `-multiscale`); `selfcal.cleanmask_shallow` (per image, empty by default) adds it with `-auto-mask s` to breizorro
  images. Without them argv, images and stage hashes are unchanged. The synthetic cut is outcome 3: the
  negative model did not drop (research/shallow-mask-551.md); not a proposed default.
- `rang-core split --chanbin` averages about 29 times faster (issue #538): on a 4,032-row × 4,096-channel synthetic MS,
  `--chanbin 8` went from 69.6 s to 2.4 s, and `--chanbin 4 --timebin 16` from 26.3 s to 9.1 s. The profile put 66 of
  the 70 s in `np.add.reduceat` over rows, which is the identity when every output row has one input row; that pass
  is now skipped there, and the sums for cells whose good weights sum to zero are taken only on the rows that have
  such a cell. Outputs are byte-identical (every file of both output MSs; a fuzz test against the old rule with NaN,
  -0.0, zero weights and bins of up to 150 rows). The 194 GB host case is not re-timed.

- `rang-core stability K --out DIR -- <gemclean arguments>` and gemclean's `RANG_GEMCLEAN_PERTURB=SEED,A` (issue #383,
  research/clean-stability-383.md): research tools for how far a clean moves when its input moves far below the
  noise. The variable multiplies every visibility gemclean reads by 1 + A u (u uniform in the complex unit square,
  hashed from seed, row and cell, so the same at any chunking or `-j`); unset, gemclean is byte-identical. The
  command runs the clean once as given and K times perturbed, without writing the MS, and reports the model-flux
  spread and a per-pixel std map of the restored image in units of the residual rms. On simulated L-band fields
  the spread at A = 7.6e-7 is about 1e-5 of the model flux (plain) and 3e-8 (multiscale with a mask), far from
  #68's 13 % on dev-smoke; the real-field spreads are host runs.
- Tiled reads of rows out of order (issue #242, research/tile-cache-242.md): the tile cache now holds twice the tiles
  one row band of the read region spans (at least 64, at most 512 MiB) and drops other bands' tiles before clearing,
  so each tile is read once; on 128 channel tiles per band, 8,192 tile reads become 1,024. Ascending reads (every
  stage's) already bypass the cache since #439 and are unchanged. `_core.tile_reads()` counts the tiles read. Values
  are byte-identical.
- `gemclean -doppler-factors FILE -doppler-grid START WIDTH N [-doppler-mode bin|split]` (issue #226,
  research/gridder-doppler-226.md): each visibility is gridded at its own barycentric or LSRK frequency, from the
  per-row frame factors `rang-core line doppler-factors MS OUT` writes, so no Doppler-regridded MS is written. Off
  unless given; without it gemclean is unchanged. On a simulated 8 h HI track `bin` equals L6's nearest regrid and
  `split` its linear one when the channel widths match, and wider output channels equal regridding at the input
  width, then averaging; no quality claim. Unmeasured on real data.
- Selfcal Sd terms take `start` (issue #535, off by default, byte-identical off; research/sd-start-535.md). From
  Sd's zero start, while an offset is beyond ±90° the delay step has the wrong sign, and the delay can end on the
  delay response's first sidelobe (1.43/bandwidth, 1.67 ns at L band), a local minimum, even without noise.
  `start: phase` starts the offsets from a phase-only least-squares solve over all baselines. On the synthetic cut
  (amendment 1, seeds 551-553), noiseless ±180° goes from 49 antenna-hand solutions on the sidelobe to none, and
  noisy ±180° phase p95 goes from 169-172° to 34-36° (s1 2). No case gets worse by more than 0.2 %. `start: offset`
  (the refant baselines only) failed its cut at low SNR and is kept as experimental. Unmeasured on real data.
- `uvcontsub_flagger` `transform_precision: complex64` (issue #185, research/tricolour-exact-185.md): the step's
  smooth fit repeats Tricolour 0.2.1's NumPy 2 `fft`/`ifft` round trip bit for bit (a port of pocketfft's complex
  transform, `core/src/pocketfft_c.rs`), where the default `float64` uses an exact DFT that differs by about 2 ulp and
  so flips threshold cells (413 of A1's 530). On 24 synthetic windows the option gives Tricolour's cells exactly (0
  differing; `float64` 1 cell on 4). Off by default; channel counts with a prime factor above 5 are refused. The A1
  and S-band reads are left to a host.
- The archive weights are kept (issue #536, research/weights-keep-536.md). Before the first write of WEIGHT, SIGMA,
  WEIGHT_SPECTRUM or SIGMA_SPECTRUM (by `apply` with `calwt`, `apply.reweight` or `data.write_weights`), the write-back
  session saves those columns, as the MS had them, once as weight version `rang_original`
  (`<ms>.flagversions/weights.rang_original`, beside the flag versions); a later run never replaces it, and a save
  that fails stops the stage before any weight is written. `rang-core weightversions MS list | restore [NAME]` lists
  and restores them (restore first saves the weights it replaces). Before, the three stages overwrote the input
  weights in place with no copy, as CASA's applycal, statwt and initweights do; on MeerKAT this lost katdal's
  per-channel L0 weights for good. Values written into the MS are unchanged; the version costs one more float per
  visibility on disk, only for an MS whose weights rang changes.
- `flag.known_rfi: meerkat_s` (issue #183, research/sband-known-rfi-183.md): MeerKAT S band's known RFI, the
  Globalstar downlink 2483.5-2495.0 MHz (the one source SARAO's S-band page names), on every baseline, before and
  after the strategy. Off by default; refuses non-MeerKAT and non-S-band data; S4 holds none of the band. The
  baseline length below which the band matters is unpublished and unmeasured, so it is not used.
- `config check` and `run` warn when a Tricolour strategy runs on channels more than twice as wide as the ones it
  was written for (issue #203): the named strategies and byte-identical copies of their files are written for MeerKAT
  4k L-band channels (208.984 kHz), and their frequency windows count channels, so on 8x averaged calibrators each
  window spans 8x more MHz (the dominant cause of the showcase's 96-97 % flagged, research/cal-avg-flag.md). The
  warning points to flagging at the native resolution and averaging after with `rang-core split`; docs/howto/flag.md
  gains that recipe (issue #399). A warning only: no output changes.
- Selfcal Sp terms take `solver_step: least_squares` (issue #533, off by default, byte-identical off;
  research/sp-phase-from-ap-533.md sections 6-8). QuartiCal's phase-only step, which rang reproduces, divides each
  visibility by its amplitude, so the step shrinks with the visibilities' signal-to-noise. Sp then stops
  unconverged at 50 iterations on noisy data, with an error that grows with the starting phase offset. The option
  takes the least-squares Gauss-Newton step instead, halved on every other iteration as `diag_complex` is (the
  simultaneous per-antenna step overshoots otherwise). On the synthetic cut (amendment 2) it lowers the phase p95 in
  every case, from 151-171 deg to 13-15 deg at +-180 deg offsets and s1 2, in 18 iterations instead of 50.
  Unmeasured on real data.
- `gemclean -multiscale -no-negative-from-scale S` (issue #419, off by default, byte-identical off;
  research/no-negative-scale-419.md): scales of at least S pixels (or `Sbeams`) pick no negative
  component, as under `-no-negative`, while scale 0 and smaller scales stay signed. On the frozen
  synthetic cut it made no difference that matters: the cut's negative model is on scale 0, where
  `-no-negative` doubles the residual. The ESO 137-006 case it targets is not measured.
- Flag strategies take a task `antenna_outliers` (issue #186; research/antenna-outliers-186.md; it runs
  only where a strategy lists it, unmeasured on real data). Per channel it compares each antenna's
  baselines, over the whole scan, with the array's, and flags all the antenna's baselines where their
  median stands out by more than `nsigma` (default 5). This finds scan-long antenna-local RFI that
  one baseline's time and frequency medians cannot see. Kwargs: `nsigma`, `min_baselines` (3),
  `freq_extend` (0).
- `rang-core replay RECEIPT --into DIR [--input RECORDED=PATH] [--check]` (issue #391): reruns a receipt's
  command on copies of its inputs and compares the outputs, reporting `reproduced`, `differs` (with the files),
  `not compared` or `inputs changed` and the environment differences; run times, time stamps in names and memory
  figures are not compared. The quickstart run reproduces.
- Receipts (issue #315), schema `rang.receipt` version 6: `cwd` records the directory relative paths
  resolve against; `environment.dependencies` records the versions of NumPy, astropy,
  `astropy-iers-data` (the IERS tables behind the parallactic angle) and PyYAML always, and of SciPy,
  xarray, zarr, katdal, Dask, python-casacore, JAX, ONNX Runtime, katbeam and eidos when the command
  imported them; `environment.cpu` records the CPU model, the x86-64 features the kernels dispatch on
  and the SIMD level the gridder, gemclean and leakage kernels chose (new `rang._core.simd_dispatch()`).
  No result changes.
- Tests (issues #162, #125): `tests/test_thread_identity_162.py` checks in CI that gemclean's images
  (Högbom; multiscale with joined channels) are byte-identical at 1, 3 and 8 threads and that selfcal's
  gain stores (Sp, Sa, Sd) are byte-identical at 1 and 4 threads and in chunks over 2 processes, on A1
  small. `tools/determinism_matrix.py` gains `base --until STAGE` and `run --stages S,...`.
- `calibrate.phase_least_squares` (issue #428, off by default, byte-identical off, unmeasured at full size;
  research/phase-lsq-428.md): calmode `p` solves (G, Gpol) minimise the weighted least-squares cost, as DDECal's
  phase-only modes do. It uses the CASA phase-only datum with weight |sum w V conj(M)| instead of its square, and
  needs `average_freq`. On the frozen synthetic cut it equals a least-squares reference to 3.4e-7°; the default and
  the CASA datum are 0.44° and 0.19° away at noise 0.3, and 1.1° and 1.5° at noise 1. Batch-list row `phase-lsq`.
  Owner calls for #507, #524 and #428: research/owner-calls-2026-12-15.md.
- `apply.reweight.mode: stokes_v_diff` (issue #417, off by default as the whole stage, unmeasured on real data;
  research/vdiff-reweight-417.md): the noise per block from adjacent dumps' Stokes V differences, which cancel
  slowly varying V (sky, leakage) on short baselines. On weights-48's simulations it passes the frozen bounds, and
  on a new case with 3-sigma slow V on the 10 shortest baselines it keeps their weights within 0.12 %, where
  `stokes_v` halves them. Batch-list row `vdiff-reweight`.
- Negative weights (issue #507, option B of research/owner-calls-2026-12-15.md): every pipeline command and
  `config check` warn once when the weight column the stages use (WEIGHT_SPECTRUM or WEIGHT) holds a negative
  weight in the rows sampled for WEIGHT_SPECTRUM (row 0, each data description's first and last, 16 spread).
  rang still uses the weights as given, as WSClean does; no result changes.
- MS reader off Unix (issue #529): `RANG_READ_SCATTER=auto` (or `auto:<share>`, default 0.5) reads a tile's pieces
  directly only where they cover at most that share of the tile's span, keeping the span read and copy for whole
  cells (glacier's #462 timing: direct reads 30 % faster on channel slices, 2.35x slower on whole cells). Off by
  default, not yet timed; output bytes equal either way.
- `rang-core lightcurve --gridder wstack` (issue #217): its help now states the w-stacking floor nash measured. At
  WSClean's defaults (64 layers, kernel 7, padding 1.2) it is about 1.9 % of the peak at the image edges and 0.11 % in
  the inner half against the exact wgridder (the default gridder). WSClean 3.6 and 3.7 show the same floor, and rang
  matches them to 6e-7 of the peak (`research/results/wstack-217/`). New options `--wstack-layers`, `--wstack-kernel`
  and `--wstack-padding`: kernel 15 with padding 2 brings the edges to about 0.16 %. Defaults unchanged, so default
  outputs are byte-identical; non-default settings are recorded in the summary's `settings.wstack`.
- Line stage (issue #221): `line.doppler.one_pass: true` subtracts the model (L5) and the uv continuum (L7) as the
  Doppler regrid (L6) reads each chunk, so only the regridded MS is written. The input MS's CORRECTED_DATA and FLAG
  are not rewritten twice, and the input MS is left as it is. The regridded MS is bit-identical to the step-by-step
  path's in tests (nearest and linear, WEIGHT_SPECTRUM or WEIGHT, flags the fit adds). Steps already recorded in the
  MS are skipped and interrupted ones refused. Off by default, not yet timed on the gate cut.
- Flag strategies: `sum_threshold` takes `input_flags: missing` (issue #181; default `values`, Tricolour's rule,
  byte-identical). With `missing`, samples flagged at the time of a SumThreshold pass are left out of its windows, as
  AOFlagger's masked kernel, so input flags (which enter as zero) are no longer detected and grown. On a held-out A1
  small with the shipped default strategy, new flags fall 7 % and the false-positive rate on clean cells 0.243 to
  0.218, for 0.6 points of strong-RFI recall; the growth the issue reports did not occur in the simulation, so the
  claim waits for a real-calibrator read (`research/input-flags-missing-181.md`).
- Pipeline stages warn when the MS changed outside rang-core since the last finished stage (issue #276). Each
  finished stage records the size and time of every file in the MS's root directory in `state.json`. Before the
  next stage runs, a difference is a warning that names the files, and with `--strict-inputs` a refusal. No data
  is read, and `table.lock` is left out. MSv4 stores are not checked.
- `rang-core sdp-cal SOURCE MS OUT` (issue #395) writes SARAO SDP's archived K, B and G solutions (`sdp.cal`) as
  CASA tables for an MS made from the same MVF archive. `OUT.KB` holds the delay times the bandpass, `OUT.G` the
  flux-scaled gains, and `OUT.json` the delays in ns. The solutions are read through katdal 0.24's own applycal
  sensors. Applied with `interp: linear`, they reproduce katdal's `applycal` to 5e-6 relative on a synthetic
  archive. One known difference: katdal flags the channels where the bandpass is invalid, while the table bridges
  them, as CASA does; `OUT.json` lists those channels. `meerkat.write_synthetic_mvf(cal_products=...)` writes a
  `cal` stream for tests. Real archives are not compared yet (a host run).
- Df `exact: true` (issue #418, `poltype: Dflls` only; absent by default, so configurations hash and run as
  before): solves the leakages against the full Jones product `D_p M D_q^H`, using three fixed-point steps from
  the linear solve. On a noise-free simulation with |d| = 0.08 and a 9 %-polarised calibrator without a reference,
  the leakage error drops from 6.6e-5 to 9.5e-10 and the cross-hand residual after the full-inverse apply from
  7.0e-5 to 2.2e-8. An unpolarised calibrator is unchanged, since the extra term is zero there
  (`research/df-exact-418.md`). Experimental and unmeasured on real data.
- gemclean memory estimate (issue #528): the 2n PSF phase counts the grids of the two w-planes the pass holds at a
  time since #498, not the whole plane group's, so the estimate falls where that phase binds and the group is larger
  than two (section 10 of `research/gemclean-memlimit.md`: 170 MB of 383 MB at 1024²). Images unchanged. Gate Q read
  on glacier (section 11.1): E >= M in all ten F and V cases; E fell in two of them (held-out pilot 2048² f32
  5.21 -> 4.91 GiB, 3072² f32 6.06 -> 5.40 GiB) and is unchanged in the rest. F1 at 16 threads did not move and is
  still refused at the default 8 GiB (E 8.007 GiB, peak 7.55).
- gemclean takes several Measurement Sets (issue #135): `gemclean [options] a.ms b.ms ...` images their rows
  concatenated in the order given, byte-identical to the same rows in one MS, with no `concat` step. They must share
  the band (CHAN_FREQ, CHAN_WIDTH, CORR_TYPE) and the imaged field's PHASE_DIR; the model column is written to each MS.
  `-apply-diagonal-gains` and `-replay` take one input. `rang-core image` still takes one MS.

- Release timings (issue #407): `tools/release_timing.py` times a release against the previous one on the same
  full-size input (UHF gate run D, or the dev-img-3k and dev-cal cuts) in one exclusive hold: per stage wall, CPU,
  peak RSS, the `RANG_PROFILE` record, calibrate's per-term timers and GeMClean's phase seconds, written to
  `research/results/release-timing/<version>.json`; `table` prints the CHANGELOG table. A step of the release
  checklist (`research/results/release-timing/README.md`); harness only, no code path changes, not yet run.
- Release timings on nash (issue #407, follow-up): `release_timing.py run` refuses any host but Linux (WSL included),
  takes the main checkout's heavy lock itself (exclusive; a shared hold only with `--shared-host`, labelled so),
  pins itself and every stage to `--cpus` or the first `--threads` CPUs, records host label, hold, niceness and CPUs,
  checks the user quota as well as the disk, and has `--set uhf-d` / `--set cuts`, `--dry-run` and a `receipt`
  command for the `research/tool-timings.md` rows. Harness only, not yet run.
- MS reader off Unix (issue #462): `RANG_READ_SCATTER=1` reads each run of a tile's wanted bytes straight into the
  output with positioned reads instead of reading the tile's span into scratch and copying the pieces out, as Unix
  already does with one vectored read (#439). Off by default, not yet timed (glacier,
  `research/results/read-scatter-462/README.md`); output bytes equal either way, and Unix ignores the variable.
- `flag.known_rfi: meerkat_uhf` (issue #182): the site lines of the shipped static masks (GSM-900,
  aviation transponders, DME) on every baseline of MeerKAT UHF data, the `staticall` arm of
  `research/gsec-scan3.md` as a preset. Off by default; the flag stage hash changes only when it is
  chosen. The stage refuses non-MeerKAT and non-UHF data.
- Polcal strategies for a calibrator of unknown polarisation (issue #97, `research/polcal-strategies-97.md`):
  - Xf `poltype: Xfparang+QU` fits the cross-hand phase per channel and the calibrator's fractional Q, U from its
    parallactic-angle coverage (table `Xfparang Jones`, keyword `QU`).
  - Df `poltype: Dflls` writes `DfLLS Jones`. Apply uses its full inverse, as CASA's `applycal` does.
    `reference: none` solves with no refant (CARACal's `refant=''`) on a polarised calibrator.
  - Gpol and Df `qu_from: <Xf term>` solve against the point model `[1, Q, U, 0]`.
  - Results match CASA 6.7.6 on the `poldx` simulation within C6's tolerances: X to 0.2° at most, Q and U to
    6e-5, Dflls to 4e-5, the apply to 4e-7.
  - `rang-core polfromgain MS TABLE [--caltable OUT]` (`cal_pol.polfromgain`) is CASA's `polfromgain`: a
    calibrator's Q and U from the X/Y gain ratio of a G table, with an optional copy that has the polarisation
    divided out. On CASA's own G tables it matches CASA's Q and U to 8e-10 and the corrected gains to 7e-8.
  - All keys are absent by default, so existing configurations hash and run as before. Not done yet: a CARACal
    mapping and a run of the whole chain.
  - Fixed on the way: Xf's `branch` key (issue #527) now reaches the solve. Before, `calibrate.polcal` dropped
    it.
- Xf 180° branch (issue #527): an Xf solve warns (`XfBranchJump`) and records `branch_jumps` where channels with
  SNR of 3 or more sit on the other 180° branch from their neighbours, which flips U and V on a target (reported on
  UHF 3C 286 between 680 and 750 MHz). The Xf term key `branch: continuous` (default `casa`, absent from the hash
  when not given) moves them to the branch that continues their neighbours. The table is unchanged by default.
- `rang-core qa IMAGE` (issue #394): checks an image's astrometry and flux scale against RACS, NVSS and SUMSS
  catalogue files.
  - Catalogues: VizieR TSV, CSV, FITS or VOTable exports, or CASDA ones.
  - Sources: rang's island finder, which uses PyBDSF's 3/5-sigma thresholds, or a PyBDSF source list
    (`--sources`).
  - Matching: one-to-one nearest matches within a radius.
  - Output: JSON with the median and MAD offsets, the flux ratios scaled with a spectral index, the rms and the
    dynamic range.
  - Receipt: `<image>.qa.rang-receipt.json` beside the JSON, with the record's summary under `qa`.
  - MCP: the read-only tool `qa` returns the same record without writing a file.
  - Not yet compared with aimfast and PyBDSF on real fields (a host run).
- `rang-core report RUN` (issue #342): `report.json` and a static `report.html` of a run: stage times and peak
  memory, flag fractions per stage and (from the MS, in row chunks) per field, antenna, channel and baseline length,
  per-antenna calibration amplitudes, phases and delays with amplitude-against-time and bandpass plots, image rms,
  peak, dynamic range, beam and model flux, and the selfcal rounds. Reads only; `run` does not call it yet.

- Output-hash gate (issue #508): references are keyed by platform and C runtime (`linux-x86_64-glibc2.39`,
  `win32-amd64-ucrt<major.minor.build>`), so a Linux host with another glibc (WSL's 2.43) skips, or records its
  own reference with `--update`, instead of failing with no change; `--update` on a runtime whose hashes equal
  another runtime's entry adds it to that entry's `also`. CI runs the gate with the new `--require`, so a runner
  image that moves to another runtime fails rather than skips. Outputs unchanged.
- Determinism matrix (issue #434): `tools/determinism_matrix.py base --config OVERLAY.yaml` runs the matrix on the
  gate's configuration with an overlay (`tools/determinism/`: the polarisation chain, Sp then Sa, Sd, multiscale
  with two joined channels), and the chain ends with `lightcurve`. All four are bit-identical at 1/4/8/16 threads,
  2 processes with chunking and run to run on Linux (research/determinism-matrix.md section 11). No change to
  rang's outputs.
- `apply.target_flag` (issue #184; off by default): a Tricolour strategy run on the corrected data
  (`apply.column`, or its residual against MODEL_DATA with `subtract_model`) of the target fields after the
  tables and before `apply.reweight`, its flags OR'd into FLAG in apply's write-back session, as CARACal's flag
  worker on the corrected target. Recorded in the apply summary; with no strategy apply and its hash are as
  before. Its gain on real data is not measured yet (docs/howto/flag.md).
- `calibrate.refant: auto-quality` (issue #96; opt-in): the reference antennas chosen from the calibrators' data,
  by the share of baselines with unflagged data, the unflagged fraction and the steadiness of the amplitudes
  within a scan, CARACal's choice breaking ties (`rang.cal_refant_quality`); the ranking is recorded in the
  calibrate summary under `refant_auto`. Configurations without it are unchanged. Its effect on the X-Y phase
  drift is not measured.
- CI's `rust` job also runs clippy on the extension crate (`core/py`) with warnings as errors, as the local check's
  `ext-clippy` does, at the pinned Rust 1.100.1.
- K terms take `estimator: casa` (issue #100; default unset, rang's delay and offset fit, stage hash unchanged):
  CASA's K estimator, the peak of the 8x zero-padded FFT on each antenna's baseline to the first refant refined
  by a parabola, no Gauss-Newton step, CASA's refant rule (`rang.cal_kfft`). On A1 small it gives CASA 6.7.6.14's
  K table to float32 rounding (2.9e-6 ns) with equal flags, also with the refant flagged in some intervals
  (research/k-casa-fft-100.md). For users who need CASA's K; E2-A puts it further from truth than rang's.

- GeMClean's SPECSYS follows the imaged spectral window's MEAS_FREQ_REF (issue #525): BARYCENT, LSRK, LSRD,
  GEOCENTR, GALACTOC, LOCALGRP or CMBDIPOL in place of TOPOCENT, so a cube from a regridded MS (`rang-core line
  regrid`) is labelled in its own frame. A topocentric MS (every MeerKAT MS from mvftoms or ingest) gives the same
  bytes as before; REST or a missing column keeps TOPOCENT. `fits::write` keeps one card per keyword (a later one
  replaces the earlier in place).
- `rang-core config check CONFIG MS` warns for a B or K term at `solint: inf` without `combine: scan` (and
  without its own `scan` or `timerange`) on a field with several scans (issue #109): it is solved per scan and
  interpolated in time into the target, where CASA's bandpass oracle combines the scans (the UHF D composite
  miss, research/uhf-3b-diag.md). A message only; the calibrate how-to says when each choice fits.
- `image.primary_beam: katbeam | mauch` (issue #166; default `none`): the image stage also writes `<name>-pb.fits`
  (the Stokes I power beam) and `<name>-image-pb.fits` (the restored image divided by it, blank below
  `image.primary_beam_limit`, 0.005 as WSClean's) for each channel image and the MFS image, whose beam is the
  channels' beams weighted by their imaging weights. The beam is azimuthally averaged (`rang.mosaic`), standing for
  the parallactic-angle average of a long track; the files are recorded apart from gemclean's in the stage
  summary. Stokes I only; S band has no katbeam model (use `mauch`). At the default the stage and its hash are as
  before. gemclean's own `-apply-primary-beam` and the off-axis flux check on simulated data are not done.
- `image.alpha_pb` (issue #167, research/pb-alpha-167.md; default `false`): with `image.primary_beam` and two or
  more output channels, the image stage also writes `<name>-alpha-pb.fits` and `<name>-alpha-pb-error.fits`, the
  spectral index from a per-pixel weighted fit of ln I over #166's beam-corrected channel images (channels above 3σ
  and above the beam limit; pixels where the MFS image is at least `image.alpha_snr`, 10, times its residual rms).
  On a simulated sky with the same beam, α is recovered to 0.002 inside the top channel's 10 % beam level, with and
  without `-fit-spectral-pol`, where the apparent index is off by up to 2.0. The beam model's own error on real data,
  extended emission and the WSClean comparison are not measured. At the default the stage and its hash are as
  before.
- `rang-core pbcor IMAGE OUT` and `rang-core mosaic OUT IMAGE...` (issue #168): primary-beam correction (katbeam,
  azimuthally averaged, or Mauch et al. 2020's analytic beam; blanked below `--cutoff`, 0.5) and the
  beam-squared-weighted linear mosaic, sum(B I) / sum(B^2), moved from `examples/gc-mosaic/gc_mosaic.py` into
  `rang.mosaic` (the same functions and pixels; the example keeps its rendering and runs these). `mosaic`
  defaults to `--frame icrs`. Not yet: noise weighting, a common restoring beam (#140), cubes, and the comparison
  with MosaicQueen and linmos.
- `rang-core line image`, channels without weighted visibilities (issue #208, gate L-1 row L8): gemclean refuses a
  batch whose output channel has no weighted visibilities, so a line cube with one fully flagged channel failed.
  `line image` now images the batch again around that channel and writes its planes empty (zero pixels, the
  header of the nearest imaged channel at its own frequency, no restoring beam, visibility counts 0), as WSClean
  writes them; the result lists them under `empty`. `line cube` takes an empty plane without a beam beside
  planes with one (zeros in the BEAMS table). Every other channel's planes are unchanged.
- K delay errors (issue #101): `calibrate.k_error: sandwich` (default `diagonal`, unchanged) gives
  `delay_and_offset` K solves a PARAMERR from the whole interval's Hessian, every antenna's covariance
  kept, and the residuals' sandwich, referenced to the interval's refant (error 0). On simulated arrays
  the error over the delays' scatter is 0.99-1.01 on average where the default gives 0.77 (flat noise)
  and 0.52 (noise rising 16x at the band edges, as a pre-applied bandpass leaves it); Rust
  `delay_errors_sandwich`, `rang._core.cal_delay_offset_errors_sandwich`.
- `selfcal.cleanmask_method: breizorro` for image 1 (issue #127): when the `image` stage runs before selfcal in
  the same run, image 1's mask is made from that stage's image; without it the refusal stays (exit 2, now naming
  `run.stages`). Configurations that do not ask for it are unchanged.
- `rang-core lightcurve` checks the model it subtracts (issue #213): with a `rang-core run` directory next to the
  MS it refuses (exit 2) a MODEL_DATA that the last image did not write: after the selfcal stage (its final image
  writes no model), after an image stage with `image.write_model: false`, or when calibrate, apply or selfcal
  changed the data after it. `--allow-stale-model` subtracts it anyway (for a model written outside the run,
  such as gemclean or WSClean `-predict`), `--no-model` subtracts none; `lightcurve.json` records the model's
  provenance (`model_provenance`: run state, status, image prefix, model file digests). Without a run directory
  nothing changes but the new record. The in-memory predict from the final model images (the issue's item 2) is
  not done.
- `run.stages: [..., line]` (issue #218): a `line` stage after selfcal, off unless listed (`run.stages` keeps its
  default and every other stage hash is unchanged). In order: the model transfer (#200), model subtraction (#202),
  the uv continuum (#206), the Doppler regrid to a new MS on CARACal's common grid (#204), the cube in channel
  batches with CARACal's imaging and smooth+clip mask loop (#208, #212, #171), image-plane continuum subtraction
  (#214, off) and the per-channel QA (#216). The `line` section mirrors CARACal 1.2.2's line keys;
  `rang-core line caracal FILE` maps a CARACal line section onto it and names every key refused (`docs/limits.md`).
  `rang-core line mask --scale-noise spectral` divides each channel by its own noise first (SoFiA-2's scaleNoise,
  CARACal's default, and the stage's). Not yet run on the gate MS (a local run).
- `rang-core line transfer-model MS --name NAME --channels-out N [--spectral-pol K]` (issue #200, spectral-line step
  L4): the model images of the averaged selfcal copy predicted into MODEL_DATA at the line MS's native channels. By
  default each channel takes its group's image, as WSClean 3.7 `-predict` (gemclean's predictor and rows, the bits
  of `rang-core image`'s write); with `--spectral-pol K` a per-pixel polynomial of degree K in ν/ν0 − 1 is fitted to
  the images at their CRVAL3 and evaluated at every channel, as K + 1 predicts (the predictor is linear in the
  image), so the model has no steps at group edges. WSClean parity on the line MS is a local run
  (`research/l1-line-gate.md`).
- `rang-core line mask CUBE` (issue #212, spectral-line step L9): a 3-D clean mask by smooth+clip, a clean-room Rust
  implementation of the algorithm of Serra et al. (2012) as SoFiA-2 documents `scfind` and `linker` (owner decision
  D2): Gaussian kernels of 0, 3 and 6 pixels FWHM (as boxcar passes), boxcars of 0, 3, 7 and 15 channels, 4σ by the
  MAD of the negative voxels, masked voxels replaced by ±2σ before smoothing, then sources linked at radius 1 and kept
  from 5 pixels and 5 channels with positive flux. The mask has the cube's header, for `line image --mask`.
  `rang-core line sofia CUBE --outdir DIR` runs an installed SoFiA-2 (GPL-3.0+, never imported) with a parameter file
  for the catalogue. Equal to a NumPy reference of the same algorithm in CI; parity with SoFiA-2 2.7.1 on the L-1
  cube is a local run (`research/l1-line-gate.md`).
- `flag.line_safe` (issue #196, spectral-line steps L1 and L2; off by default, every stage hash unchanged at the
  default; unmeasured at full size): `protect` takes CASA-style channel ranges (`1419.8~1421.3MHz`, `100~200`) where
  the strategy may not change a flag; after it, a row and correlation with more than `growfreq` per cent (default 50,
  CASA `extend`) of the other channels flagged is flagged across them. `galactic_hi: calibrators` flags the channels
  overlapping 1419.8-1421.3 MHz on the calibrator fields before the strategy. The stage summary records the counts
  under `line_safe`. MSv4 stores refuse it. CASA `flagdata` parity on a cut is left to a local session
  (`research/l1-line-gate.md`).
- `rang-core line image MS --name NAME [--batch K] [--mask CUBE] -- OPTIONS` (issues #208, #210, spectral-line step
  L8): a line cube by gemclean in channel batches, each batch in its own process so memory follows the batch; planes
  named `NAME-NNNN-<kind>.fits` for `line cube`. gemclean's `-channel-range s e -channels-out (e - s)` gives every
  channel byte-identical to a one-channel run (measured, and tested), so batching changes nothing. With a mask cube
  each channel runs alone with its own plane as `-fits-mask` (a 3-D mask, as CARACal passes SoFiA-2's to WSClean).
  Memory on 500 and 5,000 channels and the WSClean comparison are for the local check. A new command; nothing else
  changes.

- `rang-core line qa CUBE --ms MS` (issue #216, spectral-line step L13): per cube plane the robust rms, the predicted
  natural-weighting Stokes I noise from the MS (1/sqrt(sum w_I) over the plane's unflagged visibilities, CASA's WEIGHT
  convention; equal to the noise of a naturally weighted sum of simulated visibilities, tested), their ratio, the flag
  fraction and the plane mean (the continuum residual), as `<cube>-qa.json` (schema `rang.line-qa` 1). MS channels
  are matched to planes by frequency, so `-channels-out` groups work. The receipt and watch-page entries come with
  the line stage (#218). A new command; nothing else changes.

- `rang-core line imcontsub CUBE` (issue #214, spectral-line step L12): image-plane continuum subtraction as CARACal
  1.2.2's `imcontsub` runs contsub 1.0.5: per pixel a cubic B-spline (`--order`) with knots every `--segments` km/s
  (1000), jittered as contsub does but from a seeded generator (`--seed`, 0; contsub's is unseeded), fitted by least
  squares with the mask cube's line channels (`--mask`) and NaNs left out; `--fit-tol` as contsub's. Writes
  `<prefix>-cont.fits` and `<prefix>-line.fits`. NumPy only: the fit equals SciPy's `splrep` on the same knots to
  1e-8 (tests). contsub's knot rule is reused under its MIT licence (THIRD-PARTY-NOTICES.txt). Not ported: the
  sigma-clip automask and chained iterations. Parity with contsub itself (gate L-1, 1e-3 × rms) is local. A new
  command; nothing else changes.

- `rang-core line cube NAME` (issue #171, spectral-line step L10): gemclean's per-channel files
  (`<name>-NNNN-<kind>.fits`, every kind found or `--kind`) stacked into one `<name>-<kind>-cube.fits` with NAXIS3 =
  n, each plane's values unchanged; per-plane restoring beams in CASA's BEAMS table (CASAMBM = T) when they differ, else
  BMAJ/BMIN/BPA; SPECSYS from `--specsys` or `--ms` (gemclean itself always writes TOPOCENT, issue #525), RESTFRQ;
  `--velocity` (VRAD axis), `--drop-stokes` and all-zero channels blanked to NaN (`--keep-empty` keeps them), as
  CARACal 1.2.2's line worker does after stacking. Unevenly spaced channels are refused. A new command; nothing else
  changes.

- `rang-core line regrid MS OUT` (issue #204, spectral-line step L6): a new MS Doppler-regridded to BARY or LSRK on an
  explicit grid (`--nchan`, `--start`, `--width` in frequency or radio velocity, `--restfreq` for other lines; no grid:
  the input grid moved to the frame at the first row, CASA's default), per row by astropy's correction at the row's
  TIME for its field (the convention of `calmodels.lsrk_over_topo`), `--interpolation nearest` (CARACal's default) or
  `linear`. DATA (from CORRECTED_DATA by default, as CARACal's `datacolumn: corrected`; `--datacolumn all` keeps
  every data column), FLAG, WEIGHT_SPECTRUM and SIGMA_SPECTRUM are regridded; channels outside a row's band are
  flagged with zero data and weight; the other main columns and the subtables are copied and the spectral window
  rewritten (MEAS_FREQ_REF, CHAN_FREQ, widths). Output channels wider than 1.5 input channels are refused (no
  averaging). Pre-gate L-0: the frame factor within 10 m/s of astropy's `SpectralCoord`, nearest picks exact, linear
  exact on a signal linear in frequency, and the chain L5, L7, L6 leaves a BARY line in one channel. CASA 6.7.6
  `mstransform` parity (gate L-1) is for the local oracle check. A new command; nothing else changes.

- `rang-core line uvcontsub MS` (issue #206, spectral-line step L7): a polynomial continuum (`--fitorder`, default 1)
  fitted per row (integration and baseline) and correlation by weighted least squares to the real and imaginary parts
  over the unflagged line-free channels (`--fitspw`, `--exclude`: CASA-style channel or frequency ranges; default every
  channel, as CARACal) and subtracted in place from CORRECTED_DATA; weights from WEIGHT_SPECTRUM, else WEIGHT. A row
  and correlation with too few usable channels is flagged and left as it was. Guarded like `line subtract` (keyword
  `RANG_UV_CONTSUB`): a second fit is refused, an interrupted one resumes. Pre-gate L-0: polynomials of order 0-2
  removed to 1e-6 of their amplitude, the line kept. CASA 6.7.6 `uvcontsub` parity (gate L-1, 1e-4 × channel rms) is
  for the local oracle check. A new command; nothing else changes.

- `rang-core line subtract MS` (issue #202, spectral-line step L5; gate note `research/l1-line-gate.md`): CORRECTED_DATA
  -= MODEL_DATA in NumPy's complex64 arithmetic, bit-identical to NumPy on the same columns, as CARACal 1.2.2's line
  worker runs `subtractmodelcol`. A column keyword (`RANG_MODEL_SUBTRACTED`) refuses a second subtraction, `--add`
  puts the model back, and an interrupted run resumes without doing a chunk twice (the chunk's original rows are
  kept beside the MS until the row count moves on). A new command; nothing else changes.
- `RANG_PROFILE` (issue #443): `1` makes `rang-core run` and the stage commands write `profile/<stage>.json` in the
  run directory for each stage they execute, named in the stage's entry of `state.json`: wall; user and system CPU
  of the process and of the children it waited for (gemclean, the concurrent calibrate section); CPU per thread
  from `/proc` with the main thread apart from the rayon workers; peak and start/end resident set, page faults; bytes
  read and written (`/proc/self/io`). `spy` also records the stage with py-spy (`--native --threads`) when it is
  installed. Unset, nothing is written and every output is as before. The stages' own phase timers stay in their
  summaries. On Windows the profile holds wall, CPU and peak working set (no thread split, faults or I/O bytes); the
  module imports nothing POSIX-only. Rust-side spans (read, decode, kernel, write) are not part of this change.

- Bandpass and selfcal, odd shapes (issue #105, audit row 19): the bandpass gap filler's `assert_eq!`s
  (`core/src/cal/bandpass.rs`) are errors naming the sizes, raised as `ValueError`; `cal_bandpass.fill_gaps` names a
  gains array that is not (time, channel, antenna, hand), flags of another shape and a `fillgaps` that is not a whole
  number of channels >= 0; `cal_selfcal.freq_bins` names an empty channel selection (was numpy's "zero-size array to
  reduction operation") and a `freqint` that is not `inf`, `int` or channels, and selfcal prefixes the term and field.
  Error paths only: no output changes.
- `gemclean -help`, the WSClean options it refuses (issue #164): the help now ends with the WSClean options gemclean
  does not implement and why (-link-polarizations, -fit-spectral-log-pol, the -local-rms family and the other masks,
  two multiscale options, four channel-joining options), so users and agents (the MCP server reads the help) see them
  before a run is refused. The refusals and the list come from one table, so they cannot drift; a test checks that no
  option appears twice in the help and that each listed option is refused with its listed reason. The garbled
  `-reorder`/`-temp-dir` block and the broken `-fit-spectral-log-pol` message the issue names were already fixed.
  `docs/cli.md` regenerated. No output changes.
- Stage commands, unreadable data (issue #340, audit row 12): `rang-core flag | calibrate | apply | image | selfcal |
  run` on an MS with a missing subtable (or any table that cannot be opened) printed a Python traceback; the read
  before anything runs now refuses with exit 2 ("... cannot be read as a Measurement Set: <table>: <reason>") and
  writes nothing. An OSError during a stage (a column's data file missing, a damaged table, a full disk) fails the
  stage with exit 1, naming the path, and the state records it as failed. Tests on an MS without ANTENNA and on one
  whose FLAG data file is gone. No output changes.
- `rang-core flagversions MS|STORE list | save NAME | restore NAME | delete NAME` (issue #205): CASA's flagmanager as
  a command, on an MS's `<ms>.flagversions` and on an MSv4 store's, so undoing a flag stage needs no Python. `restore`
  first saves the flags it replaces as `rang_restore_<UTC time>` (`--no-backup`: not); `save` and `restore` are
  refused while a stage of the MS's run is running. `rang.formats.flagversions.delete` (and `msv4_flags.delete`)
  removes the list line first, then the directory. The MCP write tool is not added yet.
- `rang-core example ms-to-image DIR` (issue #316; docs audit L3, L4): writes A1 small and the MS-to-image
  tutorial's `config.yaml` and `strategy.yaml` from the package alone, so the quickstart now starts from
  `pip install rang-core` with no checkout and no Rust. The two files are package data
  (`rang/data/examples/ms-to-image/`), byte copies of `examples/ms-to-image/` kept equal by
  `tests/test_example_316.py`; the command refuses (exit 2, nothing written) when a file it would write exists.
  The wheels workflow's e2e job now writes its MS and configuration this way from the installed wheel and checks
  the configuration equals the checkout's. No result changes.
- `rang-core ingest SOURCE OUT.ms` (issue #262): a MeerKAT MVFv4 archive (RDB URL or local `.rdb`) into a
  Measurement Set with rang's table writer, without python-casacore, so also on native Windows and macOS (needs the
  `meerkat` extra). katdal's selection (`--scans`, `--targets`, `--antennas`, `--channels`, `--no-auto`, `--quack`,
  `--flags`, `--native-flags`), `--no-sigma-spectrum`, and `--chanbin`/`--timebin` with `rang-core split`'s rule
  in the same pass. Unaveraged, on the synthetic MVF archive under five selections, every MAIN column and the
  ANTENNA, FEED, SPECTRAL_WINDOW, POLARIZATION, FIELD, SOURCE, STATE and OBSERVATION columns equal katdal 0.24's
  `mvftoms.py -f` bitwise, rows matched by (TIME, ANTENNA1, ANTENNA2); the differences are row order (baselines in
  antenna order) and no FLAG_CATEGORY. Averaged, it equals an unaveraged ingest followed by `rang-core split`. Not yet
  run on a real block. `MvfLoader.select` takes `dumps` (mvftoms' `--quack`) in the same call as the other
  selections. `rang-core split` counts a time-bin edge within a thousandth of an integration as reached
  (MeerKAT's dump times jitter by microseconds).
- `rang-core split MS OUT [--field F] [--scan S] [--datacolumn data|corrected|model] [--chanbin N] [--timebin S]`
  (issue #363): selects and averages a Measurement Set into a new one on rang's table writer, no CASA. Subtables are
  copied and ids kept (CASA's `reindex=False`); SPECTRAL_WINDOW gets the averaged channels. One averaging rule for
  channels and time (within scans, fields and baselines): the weighted mean of the unflagged samples, their weight
  sum as WEIGHT_SPECTRUM, flagged with the weighted mean of all samples where none is unflagged; WEIGHT is the mean
  of WEIGHT_SPECTRUM over unflagged channels. Without averaging the selected rows keep their bytes. Checked against
  a loop-by-loop reference of the rule and by `rang-core run` on a split A1 small; **not yet read against CASA
  mstransform** (the oracle row of #363, local). A1 small, 64 to 16 channels and 8 to 16 s: 1.8 s (cloud container,
  4 cores; cut timing).
- Refused before writing (issue #388): a missing `image.gemclean` binary is now refused by `config check` and
  before the first stage (exit 2), instead of failing the image stage after flag, calibrate and apply had written.
  `tests/test_refused_before_writing_388.py` runs 13 refusal classes through `rang-core run` and checks exit 2,
  the MS's files byte-identical, no flag versions and no new columns.
- `image.scale` and `image.taper_gaussian` are read as gemclean reads them (issue #328): `3furlongs` is refused by
  `config check`, and a bare scale (`1.5` or `"1.5"`) is refused with "must have a unit, such as 1.5asec" since
  gemclean would read it as degrees; a taper's plain number stays arcseconds. With an MS, `config check` and `run`
  warn when the pixel scale is coarser than a third of the synthesised beam (lambda/B, longest baseline, top
  frequency) or the image is wider than twice the primary beam FWHM. Valid configurations are unchanged.
- One current receipt per stage across a resumed run (issue #280): a pipeline command's receipt gains `attempts`
  (the stage attempts it ran) and `supersedes` (the receipt each one replaces), and `<run>/receipts/index.json` lists
  the receipts in order and names, per stage, the receipt that counts. `rang-core watch` and the MCP `run_status`
  show it (`current_receipts`). Two commands in one second no longer write the same receipt name. Outputs unchanged.
- `flag.strategy` takes a map by role, `calibrators`, `all` or FIELD (issue #199), such as
  `{calibrators: cal.yaml, target: tgt.yaml}`: each field is flagged with its own strategy in one run,
  byte-identical to one run per strategy; the summary records each group's strategy. A path, as before,
  is unchanged. Measurement Sets only; an `A` term then needs its own `strategy`.
- `flag.pre` (issue #201): a list of `rang-core flagdata` calls (`{mode: shadow}`, `{mode: quack, quackinterval:
  8}`, ...) run in order in the flag stage before the known-RFI preset and the strategy, in its one write-back
  session and flag version; byte-identical to the same flagdata commands then `rang-core flag`. Empty by default,
  so nothing changes unless set. `rang.flagdata.run` is now `prepare` then `apply` (same writes).
- Strategy names (issue #197): `flag.strategy` and an `A` term's `strategy` take `tricolour:default` (Tricolour
  0.2.1's BSD-3-Clause `conf/default.yaml`, now shipped in `rang/data/`) or `caracal:calibrator_firstpass`,
  `caracal:calibrator_secondpass`, `caracal:target_firstpass` (CARACal's GPL-2.0 files, not shipped: fetched once
  at commit 8f7bb363 into `RANG_STRATEGY_CACHE`, default `~/.cache/rang/strategies`, and refused unless their
  SHA-256 matches). Flags are byte-identical to the same file given by path. A path works as before.

- The band warning and the imaging how-to (issue #341): `howto/image-your-ms.md` said UHF and S band "are not
  supported" while `docs/limits.md` says they run, not validated; the how-to now says so, and a stage given UHF or S
  band channels warns "UHF band runs but is not validated; the gate rows it misses are in research/uhf-gate.md and
  docs/limits.md" (`research/sband-gate.md` for S). Warning text only; no output changes.
- Docs, checking results (issue #344): `howto/check-results.md` said the CARACal comparison "has not reported"; it
  now gives E3 on E2-B (CARACal 6,926 s against rang 6,195 s) and #65's selfcal comparison (Q3 1.0375 on its first
  settings, 1.0001 with madmax flags and `-padding 1.3`). Its flag snippet read the whole FLAG column (tens of GB on a
  4k-channel MeerKAT MS); it now shows `rang-core flagdata MS mode=summary` and a chunked loop, and
  `tests/test_d1_docs.py` refuses a whole-column read of a cell column in the pages.
- MS reader and table writer from Python, a damaged table (issue #379, audit row 20): a panic in the core while
  reading or writing a table (a corrupt or truncated file the reader's checks do not catch; flipping bytes of a small
  MS found one, "capacity overflow" on WEIGHT) reached Python as pyo3's `PanicException`, a `BaseException` that the
  pipeline's `except OSError` does not catch, so the command died with a traceback. Every `MsTable` and `MsWriter`
  call and the table check functions now catch it and raise `OSError` naming the table ("internal error ... the table
  may be damaged or truncated"). After a panic in a writer the table is closed without writing more (its state may be
  inconsistent): the lock is released and later calls raise "table is closed". The writer's big-endian integer reads
  of file blocks (`be_i32`, a string bucket's header) return an error instead of indexing past a short block. No
  output changes.
- User-supplied text files with a byte-order mark (issue #387, audit row 22): Windows Notepad saves UTF-8 with a BOM,
  which broke `#format:` detection in Tigger ASCII and WSClean sky models, the first line of a flag strategy ("unexpected
  line outside a strategy") and the first name of a flag-version list. Configurations (PyYAML already skipped a BOM),
  flag strategies, sky models in every text format and `FLAG_VERSION_LIST` are now read as `utf-8-sig`, so a file with a
  BOM reads as the same file without it. No output changes for files without a BOM.
- MS table writer, the lock on macOS (issue #402): macOS took no inter-process lock, so nothing stopped a second
  writer to the same Measurement Set. It now takes casacore's `fcntl` byte-range lock as Linux does (casacore's
  `LockFile` uses fcntl on every POSIX system), with macOS's own `struct flock` layout and constants (they differ
  from Linux's: `F_SETLK` 8, `F_WRLCK` 3; the struct sizes are asserted at build time). Other systems besides Linux,
  macOS and Windows keep the stub. Checked: `cargo clippy` for both macOS targets; the two-process lock test has not
  yet run on macOS (macOS is not in the tests matrix, issue #370). No output changes.
- Flag versions, names that differ only in case (issue #386, audit row 21): `flags.<name>` and `flags.<NAME>` are
  one directory on Windows and macOS, so saving `before` next to `Before` overwrote that backup there. A save whose
  name equals a listed version's when case is ignored is now refused on every platform, so a version list also works
  on the others. rang's own names (`rang_<stage>_<UTC time>`) never collide. No output changes.
- `selfcal.terms`: a term takes its own `minuvw_m` and `gain_clip`, used in its rounds in place of the stage's
  (issue #126; CARACal's per-round cal_gain_cliplow/cliphigh and uv cuts). Not given, the term, its stage hash and
  the solve are as before.
- `data.processes: auto` (issue #289, executor local): the booked or job cores (heavy-lock hold, `SLURM_CPUS_PER_TASK`,
  PBS `NCPUS`, `RAYON_NUM_THREADS`, else this process's CPUs; `data.threads` when set) over 4 threads per process, at
  most one process per 2 GiB of the memory limit, 1 with `flag.residual` on; the run logs the value and why. Results
  do not depend on it. The default stays 1.

- `data.memory_limit_gb: auto` (issue #251): the smallest of the heavy-lock booking (`RANG_HEAVY_LOCK_HELD`), the
  cgroup memory limit, the Slurm job's memory (`SLURM_MEM_PER_NODE`, or per CPU times CPUs) and 80 % of the memory
  available, rounded down to 0.1 GiB; the run logs the value and its source. A resource key: results and stage
  hashes do not depend on it. Numbers, and the 8 GiB default, are unchanged.

- `rang-core config from-caracal CARACAL.yml [-o CONFIG] [--ms MS]` (issue #353): a rang configuration from a
  CARACal one, clean-room from CARACal's key names and schema defaults. `obsconf` roles (by name, or `all`,
  `longest`, `nearest` from the MS's scan intents with `--ms`), `prep.specweights`, Tricolour's strategy,
  `crosscal` (model, primary and secondary order, solint, calmode, combine, fillgaps), `polcal` (xcal angle, fcal
  leakage) and `selfcal` (`img_*`, rounds, gain types, solution intervals, masks) are mapped; every other key is
  listed with its reason, as comments in the file and on stderr. On the UHF and S-band gates' three paired
  configurations the converted calibration equals the hand-written one apart from keys the test lists. Not yet
  checked against CARACal 1.2.2's own shipped configurations or field roles on E2-N (local, with the oracle).
- `flag.pre` (issue #201): a list of `rang-core flagdata` calls (`{mode: shadow}`, `{mode: quack, quackinterval:
  8}`, ...) run in order in the flag stage before the known-RFI preset and the strategy, in its one write-back
  session and flag version; byte-identical to the same flagdata commands then `rang-core flag`. Empty by default,
  so nothing changes unless set. `rang.flagdata.run` is now `prepare` then `apply` (same writes).
- `apply.reweight` on scans too short for `minsamp` (issue #475): `config check CONFIG MS` and `run` warn per apply
  field whose blocks cannot reach `minsamp` even unflagged (rows x chanbin, pooled over scans with `fill`); the apply
  stage warns per field left with weight 0 on every unflagged cell and records them (`fields_all_weight_0`); the
  image stage refuses such a field instead of imaging zero weights. Weights are unchanged where minsamp is met.

- Calibration apply kernel, per-term passes (issue #516): `cal::apply` corrected one channel at a time, matching
  each term's kind and the direction per channel. It now works per row in tiles of 64 channels, one pass per term
  with kind, step and direction matched once per tile; a channel-invariant term (one solution channel: G, T) forms
  its four gain products, and to correct the branch, ratio and scale of Smith's division, once per tile. Values
  stay float64 between terms and every cell gets the same operations in the same order, so outputs are unchanged:
  dev-cal `0 differences`, tables, FLAG and all 24 MS columns equal in six runs, gain-hash and output-hash
  references unchanged; unit tests against the per-channel loop bit for bit, in float64 too (only the sign and
  payload of a NaN result under non-finite gains or data are left free, as Rust leaves them). #476's kernel bench:
  whole band K B G T Df 1.484 -> 1.007 s, G T 0.724 -> 0.313 s, 64 x 64 window 0.378 -> 0.250 s and 0.177 ->
  0.092 s (nash; glacier 33-62 % alike); dev-cal calibrate CPU 1,670 -> 1,617 s (-3.2 %), wall not resolved on a
  loaded host (cut timings, shared; `research/results/apply-terms-516/`).
- `rang-core watch` and the MCP server's `run_status`, a run read during its own state write (issue #522): the
  reader decided "run or plain directory" with one look for `state.json`. On Windows that name is missing for a
  moment while the pipeline replaces it from `state.json.tmp` (and on any system a new run has the .tmp before its
  first `state.json`), so a live run could be reported as a plain directory without stages, and a Measurement Set
  resolved to itself instead of its `<ms>.rang-run`; seen once on Windows CI. The readers now repeat the look while
  the .tmp exists (up to 2 s) and look once more when neither name was seen; a directory without a .tmp is answered
  at once, as before. `_read_json` takes the same second look. Readers only: no output changes, gain-hash and
  output-hash references unchanged.
- MS reader and table writer (issue #514): a table whose StandardStMan had columns removed by casacore
  (`removecols`) is read. Before, every command stopped with "StandardStMan column count mismatches the table":
  casacore (3.8.1, read from the bytes of its tables) moves the remaining columns' entries forward in the manager's two
  blocks (column offsets, column index numbers) and leaves the blocks at their old length, and the reader wanted the length to equal
  the number of columns bound to the manager. The first entries are now taken, as casacore does, and the stale tail
  is not read; shorter blocks are still refused. The table writer opens such a table too: a put leaves the manager's
  record as it is, and an added column drops the tail as casacore does (`table.f0` and `table.f0i`
  equal casacore's bytes on the test's case). Eleven small tables written by python-casacore 3.8.1, with its cells
  as oracle, are in `tests/data/msv2-removed-cols` (`tests/test_core_ms_removed_cols.py`); an A1 small MS rebuilt in
  the order of the fixture builder that met the fault (deep copy without rows, 6 columns removed, rows and columns
  added) is read by `listobs` and GeMClean. Tables that were read before are read by the same code; gain-hash and
  output-hash references unchanged (`research/results/ms-reader-514/README.md`).
- Calibrate, the A step (issue #521): the Tricolour port runs on each scan's corrected visibilities as `applycal`
  hands over its chunks, on a worker thread beside the apply's reads and writes, instead of after the whole apply on
  a column read back from the MS (`cal_chain.FlagAhead`; `RANG_FLAG_AHEAD=0` gives the old order). CORRECTED_DATA is
  still written, every row. Under a memory limit the step's apply chunks shrink so that a scan in the flagger fits
  beside one (dev-cal, 8 GB: 15,161 rows instead of 29,867). Python only. Outputs identical (dev-cal
  `differences: []`; 210 table files, all 24 columns and the file list of the MS equal in eight runs; 18 new tests
  against main's `flag_corrected`; gain-hash and output-hash references unchanged). dev-cal calibrate 382.6 ->
  361.8 s mean of 3 + 3 runs (-5.4 %, ranges 17 s apart; Asec 166.0 -> 151.3 s; peak RSS 4.48 -> 3.49 GB; nash, 8
  threads, shared, cut timings). Measured, not shipped: the four scans' flag calls at once are a null (100.7 ->
  99.2 s: one call already uses the 8 threads). Not changed: the CORRECTED_DATA write (31 s: the whole MS's column,
  which later commands and `dev_bench` read) and the flag calls' 100 s, so Asec still sets the stage's wall time, by
  68 s (`research/results/asec-521/`).
- Calibrate, the solves' per-block passes (issue #517): a row's weight sum for the solution times is its weight
  times its unflagged channels when the weights are the same in every channel (unit weights, a per-row WEIGHT or
  SIGMA: exact in float64, the sum's own bits; NaN, infinite and negative-zero weights and per-cell weights keep
  the sum, now in row blocks); `model_divided` (`casa_phase_weights`) runs in row blocks; per-row weights are copied
  over the channels 16 bytes at a time; the apply kernel reads and writes the bool flags without three copies a
  call. Python only. Outputs identical (dev-cal `differences: []`; 210 table files and FLAG equal in nine runs;
  34 new tests against main's path at 1 to 4,096 channels with non-finite values; gain-hash and output-hash
  references unchanged). dev-cal calibrate 423.3 -> 374.7 s mean of 3 + 3 runs (-11.5 %, ranges 46 s apart; user +
  sys 1,753 -> 1,627 s; nash, 8 threads, shared, cut timings): `row_weights` 47.2 -> 3.9 s, `_pre_apply` 60.6 ->
  43.7 s, `model_divided` 38.6 -> 19.2 s, `sigma_weights` 28.1 -> 17.5 s, all `prepare` 207.4 -> 112.7 s. Not changed: the apply kernel's
  arithmetic (a faster form changes the rounding) and Asec, 163 s (flagger core 100 s in four scans, CORRECTED_DATA
  write 26 s), which now sets the stage's wall time by 79 s (`research/results/cal-hot-517/`).
- Rust pin 1.93 -> 1.100.1 (issue #519, the bump): `TOOLCHAIN` in `rang.check`, `tools/check_all.py`,
  `tools/cold_build_bench.py` and `tools/gpu_parity.py`, `RUST_VERSION` in the four workflows and the wheel builders
  (`tools/wheel/build.py`, `build.sh`); the output-hash gate reads `rang.check.TOOLCHAIN`. Clippy 1.100.1 adds one
  lint, `needless_range_loop`, at two sites (`src/lib.rs`, a test in `core/src/cal/diag.rs`), now slice iterators.
  Gain-hash and output-hash gates byte-identical on 1.100.1 (glacier, Windows); references unchanged. Building needs
  Rust 1.89 or newer (AVX-512 intrinsics), 1.90 with the `gpu` feature (`ordered-float`); `history/` keeps 1.93.
  CI caches and every local target directory rebuild once (`research/results/clippy-519/README.md`).
- Clippy on newer Rust (issue #519): `chunks_exact(N)` with a constant `N` is written as `as_chunks::<N>()` at 77 sites
  (root crate, `core/`, the extension, examples), the one lint stable 1.99.1 raised. Clippy with warnings as errors
  passes on 1.93 and on 1.99.1; the pin stays 1.93. Gain-hash and output-hash references unchanged
  (`research/results/clippy-519/README.md`, which lists what a pin bump needs).
- `tools/dev_bench.py` gains `dev-smoke-sky-sd` (issue #520): `dev-smoke-sky` with `dev-smoke-sd`'s selfcal round (Sd,
  `solint` 120, `selfcal.average_time: false`), so the Sd solve runs on a target that holds its field and converges,
  where `dev-smoke-sd`'s stops unconverged at 50 iterations. Tool only; no result of rang changes. First bench on nash
  (shared 8 slots, cut timings): two runs, `differences: []`, 27 iterations and `converged_fraction` 0.99396 in both,
  Sd solve 31 s, whole bench 571.6 and 565.0 s, selfcal 141.7 and 136.0 s
  (`research/results/dev-bench-sdsky-520/`, `docs/agents/dev-fixtures.md`).
- `tools/dev_bench.py` gains `dev-smoke-sd` (issue #492): dev-smoke with its one selfcal round an Sd solve
  (`solint` 120, `selfcal.average_time: false`) instead of Sp, so the stock bench runs the `delay_and_offset` kernel
  and, at the `selfcal.solver_flags` default, the mad_flags pass and its FLAG write without `--set` overrides. Tool
  only; no result of rang changes. First bench on nash (shared 8 slots, cut timings): two runs, `differences: []`,
  whole bench 536.2 and 504.9 s, selfcal 113.0 and 108.3 s, 5,538,250 cells flagged by the pass in both
  (`research/results/dev-bench-sd-492/`, `docs/agents/dev-fixtures.md`).
- Calibrate with `calibrate.average_freq` (issue #513, the rest of #478): `cal_gain.frequency_averaged` computes in
  blocks of rows (its double-precision temporaries stay in the cache), and a solve on two chunks or more keeps the
  frequency-averaged arrays for its second pass instead of the loaded ones (one averaging per chunk, scratch files
  of one channel). Outputs identical (dev-cal `differences: []`; 210 table files and FLAG equal in eight runs; new
  tests at 1,024 and 4,096 channels with non-finite cells; gain-hash and output-hash references unchanged). On
  dev-cal the function and its scratch take 14.1 -> 3.8 s; calibrate 438.5 -> 428.0 s mean of 3 + 3 runs (-2.4 %,
  ranges 1.7 s apart, nash shared, cut timings; "Faster" by the note's frozen rule, about -1 % on an idle host and
  -3 % beside another job): the margin is inside what two profiled runs allow, so no gain is claimed (post hoc). The issue's other pieces (a `calwt_factor` memo, unaveraged Df's gauge loads, the whole-band
  row-weight pass) do not run on dev-cal (0 calls) and are not implemented; Df there is one load of the field,
  45 s, not the audit's 70 s of repeated prepares (`research/results/df-rest-513/`).
- `rang-core lightcurve`, one DFT pass and no per-interval grid-edge array (issue #482; both ideas are from
  Antigravity's audit): with `--channels-out M` the full-band DFT and the per-group DFT ran one after the other,
  each evaluating every phase factor; one kernel (`rang._core.lightcurve_dft_with_groups`,
  `rang.lightcurve.dft_with_groups`) now adds each sample's term to both sums in the order the two kernels did. With
  snapshots, the count of weighted samples beyond the grid edge (`outside_grid`) expanded |u|, |v| over every
  channel (132 MB per interval of 2,016 rows and 4,096 channels); it now expands only the rows that reach the edge
  at the highest frequency, 64 at a time. **No output changes**: light curve, dynamic spectrum, `outside_grid`
  counts and snapshot FITS are byte-identical. On the dev-img-3k cut (225 integrations, 1,024 channels, 32
  positions, `--channels-out 16`, 12 threads; cut timings on nash, shared host, 3 interleaved runs per arm): wall
  96.2 -> 61.9 s without snapshots (DFT 70.8 -> 36.4 s) and 152.4 -> 114.7 s with 15 snapshots of 15 integrations
  (the count 9.0 -> 0.3 s); peak RSS unchanged. Without `--channels-out` the DFT is the old path; the count is faster in every snapshot run. Tests: the one-pass kernel against the two
  kernels bit for bit at 1, 2 and 8 threads (Rust and Python), the count against the full product. The output-hash
  gate did not run `lightcurve` then (a case since issue #515); its references are unchanged. The phasor recurrence of the same issue (not
  byte-identical) is not done. `research/results/lightcurve-482/README.md`.
- Calibrate (issue #477, found by Antigravity's audit): a solve with pre-applied tables takes its weights from SIGMA,
  so its field no longer asks for the weight column (`cal_gain._Field` for K, G, B and F; the polarisation terms
  through `cal_chain._solve_pol`), and the field cache no longer reads WEIGHT_SPECTRUM from the MS and copies it to
  scratch for the fields only such terms use. Only `data.weights: as_is` read the column at all (`uniform` reads
  none). Outputs identical (dev-cal `differences: []` in both weight modes; tables and FLAG equal in twelve runs;
  gain-hash and output-hash references unchanged). With `as_is` on dev-cal 4.32 GB less read from the MS (64.26 ->
  59.94 GB) and as much less scratch written; no wall-time gain: 443.0 -> 447.5 s mean of 3 + 3 runs (+1.0 %,
  ranges overlapping; host nash, cut timing), a null (`research/results/fieldcache-ws-477/`).
- Model column write (issue #481, after Antigravity's audit): `core_model.write_model_data` (`selfcal.write_model` and
  `image.write_model`) no longer reads MODEL_DATA before overwriting it. In a chunk whose selected rows are consecutive,
  with a model image for every channel, only those rows are written and nothing is read; other chunks are read and
  written as before. The MS is byte-identical, `table.lock` included (test against the read-first path; nash dev-smoke
  with `selfcal.write_model=true`: `differences: []`); gain-hash and output-hash references unchanged. Cut timing on
  nash (dev-smoke, shared beside one 8-slot job, 3 interleaved runs): model step 17.35 -> 14.80 s, selfcal stage
  70.89 -> 69.93 s (medians; the stage figure is borderline), peak RSS 3.35 GB both. The audit's header rewrite per flush was already gone (#491) and the
  flush per chunk is kept; the `gemclean` binary's own `write_model_column` is not changed
  (`research/results/model-write-481/`).
- GeMClean, model column write (issue #481, the Rust half): `gemclean`'s own write (`-predict`, and the model update
  after imaging unless `-no-update-model-required`) no longer reads the model column before overwriting it, by the rule
  of the entry above: a chunk whose selected rows are consecutive, with a model image for every channel, is written
  as that run of rows and not read; other chunks are read and written as before, and the flush per chunk is kept. The
  MS is byte-identical, `table.lock` included (Rust test against the read-first path with runs inside tiles, gaps, a
  partial channel map and an added column; stop28 `h5.ms`: one hash per file in 16 runs of both binaries, and in a pair that predicts a second model); gain-hash
  and output-hash references unchanged. Cut timing on glacier (stop28 `h5.ms` 2048², `-j 8`, exclusive, 3 interleaved
  runs, MS in the page cache): `-predict` 2.12 -> 2.01 s (medians, 3 of 3 pairs); the imaging run with the model
  update 9.93 -> 9.97 s, a null (the write is 2.5 of 10 s and the gain is below the scatter); peak working set
  unchanged (`research/results/gemclean-model-481/`).
- Parallactic-angle rotation (issue #483, the Rust half, after Antigravity's audit): `cal/parang.rs` forms the 16
  products of `P_p` and `P_q` once per row instead of once per channel. Outputs are bit-identical (a Rust test
  against the per-channel kernel; nash dev-cal `dev_bench` `differences: []`; gain-hash and output-hash references
  unchanged). **No gain** (cut timings, host nash, 8 threads, shared, 3 + 3 interleaved runs): dev-cal calibrate
  429.3 -> 428.8 s median, the kernel alone 0.15 s per 20 M cells in both builds; the optimiser already did it
  (`research/results/parang-483/`).
- Calibrate (issue #454): the solves' chunk loads read the field cache's columns as read-only views of its
  scratch file instead of copies, when the rows are one ascending run of cached slots, every channel is read and the
  column is neither deferred nor written in the block; a write after a view moves the column to a new file, so a view
  keeps its values. Outputs identical (dev-cal `differences: []`; dev-smoke `[]` after the summary recheck; 210 table
  files and FLAG equal in six runs). dev-cal calibrate 495.3 -> 451.9 s mean wall (-8.8 %; 493.9 / 498.0 / 494.2 ->
  437.6 / 438.9 / 479.1 s, 3 + 3 interleaved, the last beside 16 busy cores), user + sys CPU -4.6 %, peak RSS equal
  (4.40 GB); 99.4 of 124.5 GB of cache reads served as views (cut timings, nash). FLAG stays a copy in a one-process
  run. `research/results/fieldcache-views-454/`.
- Batch run, shared stages, flagged fraction and a proposed nash set (issue #510; `research/batch-run.md` sections 8
  to 10, `research/results/batch-510/`): the arms of `tools/batch_run.py` share the stages they agree on. Per arm the
  runner takes `rang.core_config.stage_hash` of every stage; before each stage that an option of the list is the first
  to change, the chain's state (MS, flag versions, run directory) is kept once as a checkpoint, and every arm whose
  hashes agree up to there copies it and runs the rest, so an image option reruns image and selfcal only. On the
  `dev-smoke-sky` cut on nash, four arms with two stand-in options: 1,560 s alone, 956 s shared (39 % less; cut
  timings, shared host), and each arm's 402 hashes (stage outputs, final MS, flag versions) equal to the arm run
  alone. A first try differed in 2 of 402 files per arm (selfcal imaged its round 1 again: a copied report no longer
  had its recorded digest) and was fixed. `--no-share` runs every arm alone, `--hash-ms` and the new `same` command
  compare two roots; checkpoints cost one MS copy each and are deleted when the entry is done. Each line of the
  runner's table now ends with the flagged fraction of the arm's final MS (FLAG with FLAG_ROW, read in chunks; equal
  to python-casacore's count on the fixture) and its difference from `defaults`; reported, not read. An arm's copy
  of a read-only MS is made writable, and its flag versions are deleted with it. `research/batch-set-nash.yaml`
  writes out the set proposed for the weekly run on nash (ESO 137-006 L band and UHF block 1752418159): **proposed,
  owner to confirm**, with three open points (the inputs are other tasks' working copies; the UHF chain does not fit a
  week; bookings not measured). Not validated: full size, and a checkpoint before calibrate or apply on real stages (the
  first list with an option there runs `--no-share` and `same` on a dev fixture first). No batch run has been made.
- Batch run (`tools/batch_run.py`, `research/batch-run.md`, `docs/agents/batch-run.md`): `main`'s defaults against the
  options waiting in `research/batch-list.yaml` on a host's set of entries; the combined arm is read for harm, a
  worse one is bisected by halves, otherwise each option gets its own arm for its note's rule; `main`'s drift since the
  last run by output hashes. Validated on a simulated observation with stand-in options (culprits found as predicted,
  6 arms in 362 s, cut timing); no full-size run yet, and the set and schedule are owner decisions.
  `tools/image_terms.py` holds the real-data image terms of `research/wide-mask.md`. An ESO 137-006 image cut
  (`dev-img-eso`, `tools/dev_img_cut.py`, `research/dev-img-eso.md`) was measured on nash and is not accepted as a
  fixture: the first 1,200 s of scan 10 give every full-size verdict (four mask options worse, the base arm again equal
  bytes), but the base arm takes 1,297 s at 8 slots against the note's limit of 900 s (cut timing, shared host). The
  full-size verdict of `research/wide-mask.md` holds on today's code (M1 against M0 on regenerated data).
  `tools/dev_fixtures.py` copies only the columns a fixture keeps: a cut of an MS written by rang, made
  by removing the others after the copy, was refused by rang's reader (issue #514).
- GeMClean `-multiscale`, sub-minor loop (issue #512): the loop's gather of the scale-convolved PSF asks the cache
  for the kernel value 64 positions ahead (`_mm_prefetch` on x86-64, nothing elsewhere). No arithmetic changes: every
  FITS is byte-identical to before. stop28 `h5.ms` 2048² Stokes I cleaned to 1 sigma (1,000,000 components), exclusive
  host: the loop's seconds 24.73 -> 20.13 at 8 threads (wall 39.25 -> 34.63 s) and 28.56 -> 22.39 at 4 (wall
  52.13 -> 45.73 s); a clean to 3 sigma gains 0.1-0.3 s (medians of 3 interleaved pairs, cut timings, host glacier,
  the only CPU measured). The rule written before the runs asked for a gain in every pair and one 4-thread pair of
  the first set was slower; the 4-thread figures are a post hoc repeat (`research/results/ms-prefetch-512/README.md`).
- GeMClean weights phase (issue #496): `split_channels` gathers each output channel's kept rows straight from the
  data, with MF weighting on the thread pool and without the full `rows x nchan` gridding-weight array or the
  per-channel copies; `gridding_weights_tapered` forms its products on the pool; `grid_rows` sorts each block's
  samples into bands of grid rows before the scatter. Every sum keeps the serial order: unit tests equal bit for bit
  at 1, 2 and 8 threads, every FITS of dev-smoke (uniform MF and Briggs per-channel weights) and dev-img-3k is
  unchanged. dev-img-3k weights phase 25.26 / 29.84 / 27.62 -> 9.22 / 9.13 / 7.55 s (median 27.6 -> 9.1 s), image
  stage median 978.7 -> 955.7 s, weights-phase RSS peak 16.5 -> 14.5 GB, process peak unchanged; `grid_rows`' own
  wall did not change (cut timings, host nash, shared 8 slots, `research/results/weights-split-496/README.md`).
- Evaluation (owner, 2026-12-12; `research/eval-ladder.md`): `AGENTS.md`'s Claims section lets scientific work merge
  behind an option, off by default, on its frozen rule read on a cut; the claim is read at a batch run on `main`
  (`research/batch-list.md`; the runner is not built). `tools/scorecard.py`, a per-stage score against simulated
  truth, was measured as a screen for ideas and is not adopted (it missed three clean-mask options that failed on
  real data); it stays a research script.
- Calibrate with `calibrate.average_time`, channel chunks of B, Xf and Df (issue #478, from the Antigravity audit):
  a chunk that holds some channels reads and pre-applies those channels only; before, each of the M chunks read and
  pre-applied the whole band and cut it afterwards. The rows' weight sums come from one whole-band pass per solve.
  Df, which reads its chunks four times (the gauge test's three passes and the solve), keeps its averaged chunks in
  scratch files beside the MS after the first: 2 prepares of the field instead of 4 x M. Bit-identical: the old path
  is kept as a test reference (arrays and Df, Xf, B tables compared byte for byte), and the gain-hash and output-hash
  references are unchanged. On a 63-antenna, 4,096-channel cut (`w3.ms` field 0, K G B pre-applied, 4 threads,
  shared host) Df takes 113.8 -> 36.1 s at the default 8 GiB (2 chunks) and 487.8 -> 67.1 s at 2 GiB (9 chunks); B
  60.4 -> 38.4 s at 2 GiB (5 chunks) and is unchanged at 8 GiB (one chunk, same path); tables equal in every run
  (cut timings, glacier, medians of 3 interleaved runs; `research/results/df-chunks-478/README.md`).
- Calibrate and apply, `cal::apply::run` (issue #476, from the Antigravity audit): the per-term tables are compact.
  A channel-invariant term (one solution channel and not K or KCROSS: G, T) holds one value per (antenna, time)
  instead of one per channel of the band; an antenna with at most one slot (B, K, Df, Xf with `solint='inf'`) one row
  for all its times; and a channel-sliced chunk fills its own channels, not the whole band. Bit-identical: the old
  path is kept as a test reference and compared at 1, 2 and 8 threads, and the gain-hash and output-hash references
  are unchanged. On a synthetic 64-antenna cut (4 threads, shared host) a 64-channel window of 64 dumps of a
  4,096-channel band takes 2.27 -> 0.21 s for K, B, G, T, Df (tables 3.4 GB -> 0.8 MB) and 0.54 -> 0.10 s for G, T;
  a whole-band chunk (4 dumps x 4,096 channels) is unchanged in time within the scatter (0.93 -> 0.87 s; tables
  210 -> 31.5 MB), measured null (cut timings, glacier; `research/results/cal-apply-476/README.md`).
- Checks (issue #515): the output-hash gate runs an eighth case, `lightcurve`: `rang-core lightcurve` on image's
  outputs of A1 small (4 positions, one outside the snapshots; 4 intervals of 14 integrations; `--channels-out 4`;
  4 dirty snapshots as FITS). It hashes `lightcurve.csv`, `dynspec.csv`, the snapshot FITS and `lightcurve.json`
  without its `seconds` block and its `ms` path: 11 items, about 1 s. References added with `--add` on glacier and
  nash; GitHub's `ubuntu-24.04` and `windows-2025` runners reproduce them (six jobs); the recorded cases are
  unchanged. A four-ulp change in one target visibility fails this case alone on both hosts and both CI images
  (`research/determinism-matrix.md` section 10).
- CI (issue #433): the `tests` workflow runs the output-hash gate (`tools/output_hash_gate.py`) after pytest on
  `ubuntu-24.04` and `windows-2025`, reusing the extension the job built (about 25-40 s). GitHub's runners (AMD EPYC
  7763 and 9V45, Intel Xeon 8370C and 6975P-C, NumPy's AVX-512 dispatch on and off) reproduce the references
  recorded on nash and glacier bit for bit, so no per-runner reference is needed. `.github/workflows/output-hashes.yml`
  (workflow_dispatch) records the references on the runners as an artifact. WSL with glibc 2.43 differs from nash
  (glibc 2.39) from calibrate on, so a Linux reference holds for one glibc (`research/determinism-matrix.md`
  section 9).
- Python gridders and `core_imaging`, non-finite uvw (issue #507, after #381): `core_grid.invert` (both gridders,
  CPU and GPU) and `core_wgridder`'s `vis2dirty`, `dirty_psf`, `fits_image` and `dirty2vis` refuse with a
  `ValueError` a row that carries weight (nonzero in some channel of every weight, imaging weight or mask given)
  and has a NaN or infinite uvw; a row without weight is accepted, as before. Before, the w-stacking gridder put
  such a row's weight in a wrong cell and returned a finite image, the exact gridder returned an image of NaN (or
  "too many w planes" for an infinite w) and `dirty2vis` NaN visibilities. `core_imaging.read_ms_inputs` applies
  gemclean's reader rule: such a row is left out of the imaged rows, its UVW and WEIGHT_SPECTRUM 0, counted in
  `nonfinite_uvw_rows` with a warning. **Results change only for inputs with non-finite uvw.** Gain-hash and
  output-hash references unchanged (`research/ingest-numerics-381-382.md`, addendum).
- Calibrate, non-finite cells (issue #507, after #381): the K, G, B, F, Gpol, KCROSS, Xf and Df solves count the
  unflagged data, model and weight cells (row, channel, correlation; FLAG_ROW rows and autocorrelations left out)
  that `finite_cells` flags because they are not finite, in every path (whole, in chunks with the replayed stop,
  chunk tasks in other processes, streamed). A term with any has `nonfinite_cells` on its step and each field's
  solution record, a warning in the step's `warnings` and the log (`rang-core: calibrate: warning: G G: N unflagged
  data, model or weight cells ...`), and the chain's `summary.json` gets the total in `nonfinite_cells` and the
  warnings in `warnings`. Solutions are unchanged, and records and summaries of finite data carry no new key.
  Negative weights: no rule added (WSClean uses them as given, CASA's G and B solver skips them, its K uses them;
  `research/ingest-numerics-381-382.md`, addendum).
- GeMClean, joined minor loop (issue #487, from the Antigravity audit): a step subtracts every entry's beam patch
  from the integrated working map in one pass (rows in bands over the threads, the entries in order inside each row)
  and the entries' maps in parallel, instead of 2 kc single-threaded passes; a resync writes and clears only the
  cycle's touched pixels of its delta buffer instead of zeroing n² per entry; the integrated model is summed at the
  touched pixels. FITS byte-identical; on stop28 h5.ms 2048², 20,000 components, `-j 8`, 3 runs per arm: minor loop IQUV
  over 4 joined channels 4.93 -> 2.75 s, Stokes I over 8 channels 2.41 -> 1.86 s, wall 74.9 -> 71.3 s and
  37.9 -> 36.8 s (cut timings, glacier;
  `research/results/gemclean-joined-487/README.md`).
- Calibrate, `diag` solves (issue #486, from the Antigravity audit): an interval of 65,536 cells or more builds its
  per-antenna cell index once per solve instead of on every Gauss-Newton iteration (roles packed in a `u32`, 8 B per
  cell, held for the solve). Gains byte-identical; on a synthetic 64-antenna cut (2 intervals of 2.06 M cells, 50
  iterations, 4 threads) `ap` 1.84 -> 1.04 s, `p` 2.85 -> 2.22 s (cut timings, glacier;
  `research/results/cal-speed-483-486/README.md`).
- Calibrate, Df (`polcal(poltype='Df')`, issue #485, from the Antigravity audit): the diagonal of `N^-1` (the
  leakages' variances) is taken as `|L^-1 e_i|^2` by forward substitution on rows `i..n` only, instead of `n` full
  Cholesky solves (about `n^3 / 6` instead of `n^3`; `n = 254` for 64 antennas). Leakages, flags and chi-squared
  bit-identical; variances, errors and SNRs within 2.3e-15 relative (frozen tolerance 1e-12). On a synthetic 64-antenna
  cut (4 threads) the Df solve takes 14.41 -> 3.03 s for 1 dump x 4,096 channels, 3.94 -> 1.19 s for 4 x 1,024 and
  1.35 -> 0.74 s for 16 x 256 (cut timings, glacier); with many dumps per interval the accumulation, unchanged,
  dominates. Tiling the accumulation over 16 channels kept the bits but was 17-95 % slower and was dropped
  (`research/results/df-solve-485/README.md`).
- Calibrate, Df (issue #518, after #509): the solve's Cholesky factorisation and the diagonal of `N^-1` have AVX2
  and AVX-512F bodies (`std::arch`, chosen at run time; the scalar bodies stay for every other CPU, aarch64
  included), with columns in blocks of 8 and the vector's lanes across rows, and the accumulation reads up to 4
  adjacent channels in one pass over the rows before adding each channel's equations. The operations of each number
  and their order are unchanged: **every output bit-identical** at every level and tile width (unit tests against
  #509's reference solve on both hosts; the bench's hashes equal #485's on glacier, and main's on nash). On #485's
  synthetic 64-antenna cut (4 threads, shared hosts, 3 interleaved runs per arm, cut timings) the Df solve takes
  2.60 -> 1.50 s for 1 dump x 4,096 channels, 0.96 -> 0.61 s for 4 x 1,024 and 0.54 -> 0.48 s for 16 x 256 on nash
  (Broadwell, AVX2), and 0.60 -> 0.34 s, 0.21 -> 0.15 s and 0.14 -> 0.13 s on glacier (Zen 4, AVX-512F, the vector
  bodies alone on a quiet host). A two-lane SSE2 body was slower than the scalar code and is not built
  (`research/results/df-simd-518/README.md`).
- Calibrate, Df (issue #509, after #485): the solve's factorisation and accumulation with the same operations per
  number in other loops. Cholesky row by row in axpy form, four steps to a pass, with `L^T` kept in the upper triangle
  for the substitutions and the diagonal of `N^-1` (no transposed copy); only the lower triangle of the normal matrix
  accumulated; a cell's real and imaginary equations added in one visit per entry; a channel's flags and weights read
  once; the strided cells prefetched; buffers kept per thread. **Every output bit-identical**, the variances, errors
  and SNRs included (unit tests against the earlier solve, and the bench's hashes equal #485's). On #485's synthetic
  64-antenna cut (4 threads, exclusive, 3 interleaved runs per arm) the Df solve takes 2.55 -> 0.62 s for 1 dump x
  4,096 channels, 0.72 -> 0.21 s for 4 x 1,024 and 0.38 -> 0.14 s for 16 x 256 (cut timings, glacier). Per-baseline
  sums over the dumps of an interval reorder the additions and are not built: a proposal with a tolerance and a CASA
  comparison is in the note (`research/results/df-chol-509/README.md`).
- Convolver, `inverse_scaled` (issue #480; the idea is from Antigravity's audit): the rows between its two passes are
  the convolver's own work space, kept between calls, instead of `n × keep` complex values allocated and zero-filled
  per call (268 MB at 4096²), and a task inverts 8 columns and writes each row's values as one run, as the column pass
  of a convolution does. Bit-identical to the old form at 1, 2 and 8 threads (unit test, f64 and f32 transforms).
  **No image and no GeMClean timing changes**: the function is the inverse half of P10's find_maxima form (b), which
  is not wired, and only `p10_bench` and a unit test call it (the issue's "gridding" was wrong). In `p10_bench` at
  4096² a call takes 0.119 -> 0.077 s and form (b) over 3 scales 0.530 -> 0.398 s (medians of 3, 4 threads, shared-lock
  probes on glacier, cut timings), still 2.2 times form (a). GeMClean on stop28's `h5.ms` (2048², Stokes I and IQUV):
  every FITS equal, wall time and peak memory equal (null). A convolver it is called on keeps those rows until
  dropped (`research/results/convolver-480/README.md`).
- GeMClean, multiscale sub-minor loop (issue #488, measured null; the idea is from Antigravity's audit): the selected
  positions as horizontal runs, so that a component is subtracted from contiguous pieces of the kernel. On stop28's
  `h5.ms` (2048², Stokes I) the runs are 1.2 to 1.7 pixels long, so there is nothing to vectorise; a bit-identical
  implementation (every FITS equal) took 34.4 -> 42.9 s in the loop on a clean of 1,000,000 components and
  1.62 -> 1.65 s at 170,552 (medians of 3, shared-lock probes on glacier, cut timings), so nothing shipped. Extended
  emission on real data was not tried (`research/results/ms-spans-488/README.md`).
- Calibrate, P's angle table (issue #483, measured null): the geocentric terms were already computed once per field by
  #450; broadcasting the remaining per-antenna arithmetic gained nothing (about 10 % of the table, slower above 450
  times), so nothing shipped. A test checks the shared part keeps every MeerKAT antenna's angle bits.

- Calibrate, `calibrate.solver_flags` (issue #431): a G or B term whose first flag pass adds nothing (such as a second
  B after an A step) no longer fails with `TypeError` in `solution_times`; `solver_flags.rounds` returns the first
  solve's row weights when it does not re-solve (`research/cal-fixes-427-431.md`).
- Light curves, `--position` (issue #471): sexagesimal coordinates are read as astropy's `Angle` reads them. A
  suffixed field now lands in its own slot, and a form with a skipped field is refused as astropy refuses it:
  `12h30s` and `0d15s` used to read as 12h30m00s and 0d15m00s (a 60x position error) and are now refused; write
  `12h00m30s`, `0d00m15s`. `30m` and `15s` alone are now arcminutes and arcseconds (were whole degrees or hours, as
  astropy reads them); a fraction in a field other than the last, minutes or seconds of 60 or more, a fourth colon
  field, `:` mixed with units and a Dec in hours (`-1h`) are refused. Every other accepted form gives the same
  degrees as before, and as astropy within 1e-12 (`tests/test_lightcurve_angles.py`, 50 forms, RA and Dec).


- MCP server (issue #472): `_pid_alive` types kernel32's `OpenProcess` and `GetExitCodeProcess` (a pointer-sized
  HANDLE instead of ctypes' default 32-bit int) and reads `ERROR_ACCESS_DENIED` as alive, as
  `tools/heavy_lock.py` has since #410, so `job_status` no longer marks a live job lost when its process runs
  elevated, as another user or behind a restricted token (pid 4 read as dead before). The `gemclean` tool's
  allowlist gains `-padding`, `-super-weight`, `-weighting-rank-filter`, `-weighting-rank-filter-size`,
  `-no-negative`, `-average-channels-max-loss`, `-multiscale-cache-gb` and `-memory-limit`;
  `tests/test_mcp_pid_and_options.py` keeps it in step with gemclean's usage text (every listed option allowed with
  the right number of values, or refused with a reason). `-mem`, `-abs-mem`, `-small-inversion`,
  `-no-small-inversion` and `-no-min-grid-resolution`, also named in the issue, are not gemclean options. MSv4 stores
  through `_ms()` (the issue's third item) are not changed here.
- MCP server, MSv4 stores (issue #472, its third item): a tool's `ms` takes an MSv4 store where the command line
  takes one (`rang.msv4.is_store`, the predicate `rang-core run` and `gemclean` use): `config_check`, `run_status`
  and `run` (flag, calibrate, apply and image; other stages refused by the preflight, as `rang-core run` refuses
  them), with `rang_original` saved through `rang.msv4_flags` and a plan saying `msv4_store` and `writes_ms` true
  only for flag or apply; `gemclean` reads a store and is refused at the plan when it would write one (`-predict`,
  or no `-no-update-model-required`) or without the `[msv4]` extra. `listobs` refuses a store, saying it reads
  Measurement Sets only. An image prefix inside a store is refused, as one inside a table, and the token's
  fingerprint of a store covers every file in it (a store keeps only metadata at its top). Any other directory is
  still refused. `tests/test_mcp_msv4.py` (refusals on a bare zarr directory without the extra; plans, a flag run
  and a read-only gemclean job on the m05 store and test_msv4_image's synthetic store with it).
- Calibrate (issue #493): a `type: A` term without `interp` applies with the section's own mode: when every table
  the terms before it in the section pre-apply has one `interp` (an empty `interp` counts as `linear`), A uses that
  one, else `linear` as before. With Gsec and F pre-applying K and B with `linearvalid`, the A step between them
  applied with CASA's `linear` and, with applymode calflag, wrote `linear`'s flags around a flagged K, B or Gsec
  solution into FLAG; F then solved on them, so an antenna flagged in one fcal interval was flagged at every gcal
  time in F (and an all-flagged interval left F with no solutions), while Gsec, before A, interpolated past it.
  F's own pre-apply was never the cause: it passes `cal_gain.gaincal` the same tables and interp as Gsec. **Results
  change only for a section whose pre-applies all use one non-`linear` mode** and whose A term sets no `interp`;
  the step then records `interp_from: section`. Sections left at `linear` (every shipped example and gate
  configuration) resolve to the same terms as before; no gate reference moved. An explicit A `interp` still wins.
  The default stays CASA's `linear` (owner decision on #446). Fixture and checks:
  `research/results/f-preapply-flags/README.md`, `tests/test_f_preapply_flags.py`.
- Table writer (issue #497): the flaky `test_one_pass_equals_one_call_per_group[2-False-True]` was a Windows race:
  each flush replaced a written tiled manager's header file (`table.f<N>`) by a rename, and a process-pool worker of
  apply or flag (`data.processes > 1`) opening the MS meanwhile could find no file (`os error 2`; 6 errors in 1,653
  stress iterations). #491's skip of unchanged tiled headers removes the per-flush rename: 0 errors in the merged
  tree's stress run (`research/results/flaky-applycal-497/`). The reader's errors now name the file it could not open.
- GeMClean polarisation build without `-reorder` (issue #506, after #505): the joined run's dirty, model and residual
  images come back in their held form (`f32`, sparse) and are widened and compacted one at a time, instead of all
  entries' images widened to `f64` at once (24 dense 2048² images for IQUV over two channels). On stop28's h5.ms at
  2048², IQUV `-join-polarizations -no-reorder` over two joined channels: every FITS unchanged (30 runs), heap peak
  2.191 -> 1.989 GB (the "group of 1: clean" phase now sits under the major cycle), peak commit 2,110 -> 1,920 MB
  (-9.0 %); peak RSS unchanged (1,921 MB, set by the major cycle's predict), wall unchanged; `-reorder` and joined
  Stokes I unchanged (cut timings on glacier, `research/results/gemclean-clean-peak-506/README.md`).
- GeMClean single-channel and polarisation builds (issue #505, after #504): a compacted measurement frees its own
  uvw in the single-channel build too, and the polarisation build frees each channel's uvw once its last
  polarisation is in also without `-reorder` (the drop was guarded by `-reorder`'s file); the plan holds the row
  coordinates the residuals read. On stop28's h5.ms at 2048² every FITS is unchanged (30 runs); peak RSS single-channel
  Stokes I 1,478 -> 1,436 MB, IQUV `-join-polarizations -no-reorder` over two joined channels 2,253 -> 1,922 MB
  (eight 43.5 MB uvw copies), wall unchanged within spread; joined Stokes I unchanged. The PSF pass's second
  `Baselines` copy is left (a gridder change worth at most about 42 MB on joined Stokes I) (cut timings on glacier,
  `research/results/gemclean-uvw-505/README.md`).
- GeMClean joined channels (issue #504): a compacted measurement frees its own uvw (`GridMeasurement::drop_uvw`, now
  for any compacted measurement, not only a parked one); its plan holds the row coordinates the residuals read. On
  stop28's h5.ms at 2048² every FITS is unchanged; Stokes I peak RSS falls 1,628 -> 1,584 MB (the major cycle's heap
  1.694 -> 1.607 GB; channel 1's PSF phase, 1.649 GB, now sets the peak), wall unchanged within spread. IQUV
  `-reorder` unchanged: its polarisation build already dropped the uvw, so the issue's two copies were not both alive
  at its peak (one, the plan's) (cut timings on glacier, `research/results/gemclean-uvw-504/README.md`).
- GeMClean PSF under `-reorder` (issue #503): the polarisation build's 2n PSF pass holds one w-plane's grid at a
  time instead of two (`REORDER_PSF_GRIDS_HELD = 1`, `GridMeasurement::psf_image_held`), in the plane group's tasks
  (#498), so every bit is the same; without `-reorder` it keeps two. On stop28's h5.ms at 2048² every FITS is
  unchanged; IQUV `-reorder` peak RSS falls 1,311 -> 1,000 MB (the two 2n grids were 0.735 of its 1.374 GB peak
  heap; the major cycle now sets it), PSF and beams +0.12 s, wall +0.19 s (+0.6 %); Stokes I unchanged (cut timings
  on glacier, `research/results/gemclean-psf-peak-503/README.md`).
- GeMClean major cycle (issue #500): the prepared plan's passes (the residual's predict and grid, `dirty2vis`,
  `vis2dirty`) hold two w-planes' grids at a time instead of the plane group's four (`Prepared::holding`,
  `MAJOR_GRIDS_HELD = 2`); gridding uses the group's tasks (#498) and degridding adds each plane's term in plane
  order, so every bit is the same. On stop28's h5.ms at 2048² every FITS is unchanged, Stokes I peak RSS falls
  1.81 -> 1.63 GB at no measurable time; IQUV `-reorder`'s peak (set by the PSF phase there) is unchanged, its major
  cycle heap 1.21 -> 1.02 GB, wall +0.5 s (cut timings on glacier,
  `research/results/gemclean-major-mem-500/README.md`).
- GeMClean PSF (issue #498): the 2n PSF pass grids the plane group two w-planes at a time instead of four, in the
  group's own tasks (`wgridder::vis2dirty_multi_held`), so every bit is the same; on dev-smoke field 3 every FITS is
  unchanged, the PSF phase's peak heap falls 1.79 -> 1.44 GB (Stokes I) and 1.40 -> 1.04 GB (IQUV `-reorder`), and
  peak RSS by 99 MB and 208 MB; PSF phase +0.2 s or within noise (cut timings on nash,
  `research/results/gemclean-psf-mem-498/README.md`).
- Table writer (issue #491): `MsWriter` keeps its parsed reader between reads (dropped when a flush writes
  `table.dat`, a StandardStMan or IncrementalStMan change or a tiled header) and reads data files through handles it
  keeps open, so a read no longer re-parses the table (1.7 ms on dev-smoke's MS, nash) nor reopens files it has just
  written (2.7-3.3 ms each on Windows, the on-open scan); a flush no longer rewrites a tiled header whose bytes are
  unchanged. 300 short FLAG read-put-flush cycles: Windows 6.0 -> 1.5 ms per cycle, nash dev-smoke read 1.67 -> 0.027
  ms; without the `table.lock` fsync (kept, as casacore) the cycle is 3.9 -> 0.02 ms (Windows) and 1.9 -> 0.08 ms
  (nash). MS files, `table.lock` and every value read byte-identical; dev-cal `differences: []`, dev-smoke `[]` apart
  from the arms' own gemclean path and build hash in two summaries, stage times within noise (cut timings;
  `research/results/mswriter-short-491/README.md`).
- `tools/dev_bench.py` (issue #494): each stage's record holds its CPU seconds and I/O wait (cgroup and host PSI
  `io.pressure`, sampled D-state time), GB read and written and the host's dirty memory; a stage that waited over 2 s
  and 10 % of its wall gets a `note`, and `--expect` prints wall, CPU and wait of both arms. `--sync` (off by default)
  flushes the file system before each stage. On nash three of 18 dev-smoke stage runs were 11-20 s slow at equal CPU,
  each with a matching I/O wait, two of them with `--sync`; hashes unchanged (0 differences in 8 arms).
  `research/results/dev-bench-iowait-494/`.
- GeMClean read memory (issue #489): when #453's floor, not the output's size, sets the in-memory read's workers,
  they read ranges of the chunks the output allows (one on small reads) instead of a whole chunk each. FITS
  byte-identical (dev-smoke field 3, Stokes I `-no-reorder` and IQUV `-reorder`, 2 runs each). `gemclean_memory`
  without `-reorder` 354.0 -> 266.2 MB (nash, 3 of 3; the floor-1 target), Windows 270.4 MB; dev-smoke's read phase
  1.53 -> 0.73 GB of heap at the same read time (0.67-0.73 s); run peak RSS unchanged (the PSF phase sets it). The
  test's Windows `-reorder` bound is now 70 MB (post hoc, 1.2 x its peak). `research/results/gemclean-floor-489/`.
- GeMClean imaging weights (issue #470): `grid_rows`, `rank_filter` and `lookup_rows` in `core/src/weights.rs` run
  on the thread pool; every grid cell, the total and every looked-up weight equal the serial loops bit for bit at 1, 2
  and 8 threads, and every FITS of dev-smoke (Briggs and uniform) and dev-img-3k is unchanged. dev-img-3k weights phase
  median 30.5 -> 29.3 s (3 % of GeMClean's wall; the wall is within noise; cut timings on nash,
  `research/results/weights-par/README.md`).
- GeMClean read (issue #465): `-reorder` reads the MS once for every polarisation instead of once per polarisation
  (four passes for IQUV): each range is read and decoded once and every polarisation formed from it by the unchanged
  cell code; a weight grid of several polarisations (MF weighting without `-join-polarizations`) is filled in its old
  order, its other sources from the temporary file. With several polarisations a range holds 1/npol of the rows (at
  least 256). dev-smoke field 3, `-pol IQUV -join-polarizations`, 1536², `-j 8`: read 5.63-5.86 -> 4.48-4.80 s, wall
  within noise, peak RSS +5-21 MB; memory test `-reorder` peak heap 121.9 -> 58.9 MB (bound 227 MB); every FITS
  byte-identical, `-pol I` and the MF case included (cut timings, nash; `research/results/reorder-one-pass/README.md`).
  With #464 and #461 merged: `-reorder` peak heap 106.0 -> 53.9 MB against main `b9daa170` (nash), FITS
  byte-identical in 12 interleaved runs.
- Apply with `calwt` (issue #469): WEIGHT and WEIGHT_SPECTRUM are read only for rows calwt does not write; a G or T
  table with one solution channel scales the weights at the first channel only; without SIGMA_SPECTRUM the weight
  spectrum stays one channel wide until it is written; WEIGHT's channel median takes `np.partition`; and a group that
  holds a whole chunk is sliced, not copied. dev-cal apply 368 -> 122 s, peak RSS 11.9 -> 6.3 GiB; dev-smoke
  41 -> 26 s (medians of 3 interleaved runs, nash, shared; cut timings). Outputs byte-identical (dev-cal and dev-smoke
  `differences: []` after the recheck of build paths; `research/results/apply-calwt-fast/`).
- Flag versions (issue #467): a save reads the MS's FLAG and reads the version back in row parts on up to 4 threads,
  the next chunk read while this one is written; the version's writer no longer fsyncs `table.lock` on each flush
  (those fsyncs stalled up to 5 s on a busy host), and instead every file of the version is fsynced once before it is
  renamed into place and listed (main never fsynced the version's data files). Files byte-identical (dev-smoke and
  dev-cal `differences: []` after the recheck of run metadata, flag versions included). Save median 13.97 -> 5.99 s on
  dev-cal, 2.27 -> 1.31 s on dev-smoke, at 0.3-1.9 s more CPU; dev-cal apply 123.2 -> 111.0 s in the probes (cut
  timings, nash). One thread, given flags or a field cache keep the one-reader path.
- Calibrate, KCROSS and Xf (issue #484): the accumulation runs in parallel over 64-channel blocks instead of over
  solution intervals, which at `solint: inf` are one or two, so it ran on one or two threads. Each channel still
  sums its rows in their order: solutions are bit-identical (dev-cal `differences: []`, 3 pairs). Kernel on
  40,000 rows x 1,024 channels at 10 threads: KCROSS 2.6-3.2 -> 0.32-0.44 s, Xf 3.7-4.1 -> 0.49-0.50 s; on dev-cal
  (`average_time` on) 0.10 -> 0.044 s and 0.13 -> 0.05 s per term, calibrate within noise
  (`research/results/crosshand-par/`).
- MS reader (#461): boolean tiled columns (FLAG) read with rows in ascending order no longer go through the tile
  cache: the bytes holding each piece's bits are read once and unpacked straight into the output, eight values at a
  time. FLAG reads -57 to -61 % on dev-smoke (read calls, warm cache, nash); flag stage `read` 2.53 -> 2.13 s, apply
  `apply_read` 2.63 -> 2.28 s (cut medians); outputs byte-identical on dev-smoke and dev-cal. Reads into reused buffers
  (#460) were measured and dropped: peak RSS +0.3 to +1.0 GB per stage (`research/results/reader-reuse-2/`).
- Selfcal (issue #466): the Sd solver-flag pass's new flags go into FLAG in merged blocks, not one read and one flushed
  write per run of rows. The rule took 0.02 s on A1 small. The write took 15.4 s, over 1,625 short runs, and now
  takes 0.03 s. The output-hash gate's `selfcal-sd` case went from 17.1-18.2 s to 5.7-6.4 s, and the whole gate from
  36.3-38.9 s to 25.5-28.9 s (glacier, exclusive). dev-smoke with one Sd round: selfcal median 132.1 -> 112.2 s, the
  gain in 2 of 3 rounds (nash, shared).
  Flags, summaries and every hash are unchanged (`research/results/madflags-speed/`).
- Calibrate (issue #455): the secondary block (Gsec, Asec, F) now also runs in its child process beside the
  polarisation solves on Windows (#82; it was serial there). The spawned child no longer runs the caller's
  `__main__` again: a script that called `cal_chain.run` without an `if __name__ == "__main__":` guard repeated its
  own work in the child beside the parent's writes to the same MS (on Linux too). If the child's arguments cannot be
  pickled, the block runs in the parent and the log says why. dev-smoke on glacier: `differences: []` against
  `RANG_CAL_CONCURRENT=0` in 3 of 3 pairs; calibrate 58.5 -> 49.3 s, medians of 3 interleaved runs (cut timing,
  shared host). `research/results/cal-concurrent-win/README.md`
- GeMClean read memory (issue #464): a chunk's DATA and WEIGHT_SPECTRUM are read as `f32` from the column's own
  bytes instead of a converted copy, and FLAG's bytes are taken instead of cloned. `gemclean_memory`'s `-no-reorder`
  peak heap 404-411 -> 354 MB on nash (356 MB on Windows), `-reorder` 121 -> 99 MB; the rise from 307 MB was #453's
  read-worker floor forming the case's two chunks at once (by design; 306 MB with the floor at 1). FITS byte-identical
  (`research/results/gemclean-mem-464/`).
- MS writer (issue #457): a tiled storage manager no longer opens, stats and closes its tile file for each row it
  adds when the file is already long enough, which was 84 % of creating a flag version. Files are byte-identical
  (dev-smoke and dev-cal `differences: []` after the recheck of run metadata, the flag versions included).
  Creating a flag version takes 1.8 -> 0.25 s on dev-smoke and 3.3 -> 0.43 s on dev-cal, every flag-version save
  uses 1.4-3.2 s less CPU, and the apply stage's wall is unchanged within host noise (cut timings, nash). The issue's
  two 8 s parts were one save counted twice by an earlier probe. `tools/dev_bench.py` now also hashes and compares
  each stage's `<ms>.flagversions`.
- Checks (issue #459): the output-hash gate runs a seventh case, `selfcal-sd`: one Sd selfcal round on image's outputs
  at the `selfcal.solver_flags` default (`auto`, so QuartiCal's mad_flags pass runs, #436; 5,193 cells flagged on A1
  small), hashed like the selfcal stage plus the summary's `solver_flags` record. References added for `win32-amd64`
  (glacier) and `linux-x86_64` (nash) with the new `--add`, which records only a platform's missing cases after the
  recorded ones match; the six existing stages' hashes are unchanged. Turning the pass off fails the gate. The gate
  takes 39-43 s on glacier and 44-50 s on nash instead of 20-32 s (`research/determinism-matrix.md` section 7).
- MS writer (issue #442): a tiled column put no longer builds a run list per row and looks each run's tile up; a
  cell's spans per tile are computed once per cell and tile shape and copied with one tile lookup per row and tile
  (one span per tile row instead of one run per channel for FLAG), and `put_bits` packs eight booleans per multiply. Table files are
  byte-identical: dev-cal (`--stages flag calibrate apply`) `differences: []` in three rounds, dev-smoke equal except
  the extension hash and worktree path in two summaries. Cut timings, nash, shared 9 slots, means of 3: FLAG `putcol`
  in the flag stage dev-cal 87.1 -> 5.0 s, dev-smoke 12.8 -> 1.1 s; dev-cal flag 542.6 -> 504.2 s, calibrate 852.9 ->
  775.2 s, apply 165.4 -> 120.5 s (-20 % without one slow main run); dev-smoke apply 28.9 -> 21.3 s (`research/results/writer-spans/README.md`).
- Flaky tests (#452, #449): `gemclean_memlimit::estimate_bounds_the_peak_and_changes_no_image` images 1024²
  instead of 256² and asserts that a modelled phase, not the read's measured peak, sets the estimate. At 256² a debug
  build's PSF pass peaked 5-7 % above its model, past the 3 % margin, and the read's run-to-run peak decided whether
  that showed (9d2cbef3, nash: 19 of 36 failed). In release, and since #440, the check compared the read's peak with
  itself. At 1024² the estimate is 26-32 MB above the peak in 187 of 187 runs (nash and glacier, debug and release).
  The estimate is unchanged. #449's vanished file was the MCP job's `.json.tmp`, already handled by #438 on main (the
  failing run's branch predated it): no code change; `research/results/flaky-tests/README.md`.
- `tools/heavy_lock.py run` on Windows (issue #373) resolves the command's program before it queues: a bare name on
  the caller's PATH, as the shell would (`CreateProcess` searched System32 first, so `bash` from Git Bash started WSL),
  a relative program such as `.venv/Scripts/python.exe` made absolute against the current directory. A program that is
  not found, or a bare `bash` that still resolves to WSL's launcher under Git Bash, ends `run` with 127 and a hint
  before it takes a ticket, instead of failing after the lock wait. POSIX unchanged; lock files and queue unchanged.
  A test now also covers #410's fix (in since 81d60c8c): a waiter's sweep keeps a hold whose pid answers access denied.
- `rang-core config check` (#324, #327, #329, #333): reports every problem at once (refusals, missing files and
  the MS checks together; checks that need resolved fields are named as "not checked" instead of hidden); one
  bad term type gives one error, not one per reference to its list's names, and references to a missing term
  name collapse into one line; refuses a `flag.column` or explicit `image.column` the MS lacks unless an earlier
  stage of the run writes it; `--all` help and docs now say it checks for every stage. Messages and checks
  only, no output changes.
- MS reader (issue #439, second step): numeric tiled columns read for rows in ascending order (ranges and the stages'
  row lists) no longer pass through a tile buffer: each tile's runs of the requested rows are read with one vectored
  read straight into the output cells (gaps into one reused scratch buffer), and only the span between the first and
  the last byte needed is read. Booleans and other row orders keep the tile cache; off Unix the span is read and
  copied. No `unsafe`. Outputs byte-identical (`dev-cal` `differences: []`; dev-smoke and dev-img-3k differ only in
  the summaries' paths, binary hash and timings; hash gates). Cut timings (nash, shared 8 slots, three interleaved
  dev-smoke pairs): read seconds flag 3.0-3.2 -> 2.5-2.6 s, apply 3.2-3.4 -> 2.6-2.8 s, GeMClean 4.1 -> 3.2-3.4 s,
  calibrate 11.6-11.9 -> 10.2-10.6 s; stage walls within the host's spread; read micro-benchmark -22 to -35 % wall,
  user time 2.7-5x lower (`research/results/reader-reuse/README.md`).
- Weekly GPU parity (owner's approval 2026-12-10): `tools/gpu_parity_weekly.py`, run on glacier by the Task Scheduler
  task `rang-gpu-parity-weekly` on Sundays at 22:00, refreshes a detached worktree to `origin/main`, runs
  `tools/gpu_parity.py` there (heavy lock and GPU booking as before) and logs to `outputs/gpu-parity/<date>.log`. Only
  a real parity failure (a GPU test or the fixture comparison failed on an adapter) is filed, as a comment on the open
  issue `Weekly GPU parity failed` or as that issue on v0.7.0; infrastructure failures are only logged.
  `tools/gpu_parity.py` now records a failing part's test names and output tail (`docs/agents/gpu-parity.md`).
- Apply (issue #450, step 2 measured, not built): the overlapped apply's threads do not contend for the GIL
  (dev-smoke, main dfdeffbd: worker compute 11.3-11.6 s overlapped vs 11.4-12.1 s serial at the same CPU, the same
  0.4 s wait in both modes; the loop at its 3-chunk pipeline bound, 16.1 / 17.8 s). Moving `_compute_chunk`'s NumPy
  into the Rust kernel would save at most 3.5-3.6 s of a 35 s stage (derived), so it is not built; the flag backup
  (8.4 s), `WriteBack.begin` (8.2 s) and the native writer's CPU are the larger parts (nash, shared 8 slots, cut
  timing; `research/results/apply-rust-chunk/README.md`). No code changed.
- Calibrate (issue #82): the secondary section (Gsec, Asec, F) runs in a child process beside the polarisation
  solves when the resolved terms show they are independent (no shared table, disjoint fields, extendflags first);
  otherwise, and on Windows, with `RANG_CAL_CONCURRENT=0`, solver flags, workers or no field cache, serially as
  before. The parent writes its held flags before the spawn and reads the MS with a known row count while the
  child writes (`MsTable(path, rows)`, a new optional argument). Byte-identical: dev-cal `differences: []`; dev-smoke
  every flag, table, MS file and FITS image equal (2 run-metadata JSON differences: interpreter path, extension
  hash). dev-cal calibrate 947 -> 718 s wall (-24 %, median of 3 interleaved, every branch run below every base
  run; nash, shared 10 slots, cut timing), CPU unchanged, parent and child peak RSS 7.0-7.4 GB against 5.0-5.3 GB
  (`research/results/cal-concurrent/README.md`).
- Apply (issue #450): with `data.processes: 1` the CASA apply overlaps each row chunk's correction (on a worker
  thread) with the write of the chunk before and the read of the chunk after (`core_tasks.overlapped`, the loop of
  #174's flag overlap), and P's CASA-frame angle tables compute the antenna-independent apparent place once per field
  instead of once per antenna (`cal_pol.angle_table_at`: dev-smoke 5.11 -> 0.14 s, dev-cal 6.95 -> 0.16 s, the same
  bits). Outputs are byte-identical: dev-cal (`--stages calibrate apply`) `differences: []` at processes 1 (two rounds)
  and 4; dev-smoke equal except the interpreter path of two summaries (two worktrees). Apply stage, nash, shared 8
  slots, cut timing: dev-smoke 42.8 / 43.9 -> 31.1 / 31.7 s (140 -> 187 % CPU), dev-cal 272.3 / 266.6 -> 172.0 / 207.7 s
  (158 -> 224 %); peak RSS up to 0.55 GiB more (three chunks in flight) (`research/results/apply-overlap/README.md`).
- Calibration interpolation (issue #446): new opt-in time mode `nearestvalid` beside `linearvalid`: per antenna,
  solution channel and parameter the nearest unflagged solution (the earlier on a tie, as CASA's `nearest`), flagged
  only where that element has no unflagged solution; rang's, not a CASA mode. It is taken wherever `interp` is
  (`calibrate.<primary|secondary>.terms[].interp`, `apply.targets[].interp`, `rang.applycal`, `rang.cal_apply`), also
  as `nearestvalid,<freq>`. The in-chain `type: A` term gets an `interp` key: one entry (such as `[linearvalid]` or
  `[nearestvalid]`) for every table the step applies, checked when the configuration is read; without it the step
  applies with `linear` as before, and the key is left out of the resolved term, so the calibrate stage's hash is
  unchanged. Defaults are unchanged (CASA's `linear`): no outputs change (gain-hash and output-hash gates, test suite).
  Kernel tests: `nearestvalid` equals `nearest` bit for bit without flags and `nearest` on the table with the flagged
  solutions deleted (leading, middle, trailing, runs; every thread count), per receptor, all flagged, ties.
- GeMClean read (issue #447): `-reorder` (the default with joined polarisations) forms the MS's rows on W workers
  in ranges of a chunk over 2W rows (at least 256 rows), W at a time, handed to the sink in row order on the calling
  thread while the next W form; the rows in flight stay at most one chunk's, so the memory bound needs no new budget.
  dev-smoke field 3, IQUV joined, 1536^2, `-j 8`: read 21.3-22.0 -> 5.4-5.5 s (3.9-4.0x), GeMClean wall 112.3-113.2 ->
  95.3-96.6 s, peak RSS 1.43 -> 1.44 GB; every FITS equal to main 2813d0fc. `gemclean_memory`'s `-reorder` peak heap
  220.5 -> 123.5 MB (bound 227 MB) (cut timings, nash; `research/results/gemclean-reorder-par/README.md`).
- GeMClean read (issue #453): the output-size bound on `read_ms`'s workers no longer goes below a floor of four
  chunks holding at most 1 GiB of complex cells (still under the 2 GiB budget, the pool's threads and the chunk
  count), so small inputs read in parallel too. dev-smoke's image read 3.9-4.4 -> 1.2-1.3 s (3.4x) for 0.11-0.24 GB
  more image peak RSS (1.69 -> 1.80-1.93 GB); dev-img-3k, already at six workers, unchanged. Every output equal to
  main on both fixtures (cut timings, nash; `research/results/gemclean-read-floor/README.md`).
- GeMClean read (issue #440): `read_ms` reads and forms the MS's row chunks on several workers into fixed places in
  output arrays allocated once at their size (row masks read once, on the pool; chunks taken in row order; first
  error in row order returned), and `-channel-range` / `-average-channels` compute each output cell on the pool.
  Workers are the pool's threads, capped by 2 GiB of complex cells in flight and by the output's size (the read's
  peak stays under twice the output). A source read through the extension and `-reorder`'s sink stay serial (#447).
  Byte-identical against fb8aa11e: dev-img-3k and dev-smoke every FITS, MS file and report equal (the summaries
  differ only in interpreter path and binary hash), and a unit test at 1 and 4 workers and the sink. dev-img-3k
  (nash, shared 8 slots, cut timing): read 63.0 / 64.3 / 63.2 -> 15.5 / 14.7 s, image stage 1,040.7 / 1,037.7 /
  1,043.1 -> 1,010.3 / 993.1 s, peak RSS unchanged (18.09 GB); dev-smoke's read is unchanged (6.5-6.7 -> 6.1-6.4 s),
  as the output-size cap keeps its peak RSS at 1.69 GB (an uncapped build read 1.3 s at 2.3-2.6 GB)
  (`research/results/gemclean-read-par/README.md`).
- Stimela Ninja recipe (#70; pull request #72 by Sphesihle Makhathini; `research/ninja-recipe.md` section 5):
  `recipes/rang_ninja.py` reads the cabs of the Stimela 2 recipe (`recipes/rang-cabs.yaml`, unchanged) instead of a
  second copy in Python, and orders the four steps with explicit `after` edges, so the chain runs in order at any
  `execution.max_workers`. The entry `chain` and the single cabs (`...:calibrate --force`) are kept. Changed for
  a recipe of your own written from the 0.6.0 how-to: the cabs and `chain` no longer have an `ms` output, so order
  your steps with `after=[...]` instead of wiring `ms` from the step before, and the keys of `CABS` are the cabs'
  names (`rang-flag`, was `flag`; the module names `flag`, `calibrate`, `apply` and `image` are unchanged). The
  `stimela-ninja` extra pins Stimela Ninja 0.2.0b1 and Dosho 0.2.0b2 (was 0.1.0); below Python 3.14 it does not
  install into one environment with `recipes`. The how-to installs from a clone, since the recipe is not in the
  wheel. `ninja` exits 1 for both a failed stage (rang exit 1) and a refusal (exit 2), naming the return code.
  On A1 small every MS column, calibration table and FITS pixel is bit-identical to the four commands by hand; a
  second run skips every stage, a failed stage resumes after the repair, and without the edges the chain fails at
  four workers (reruns of 2026-12-09 and 2026-12-10, sections 5.5 and 5.6). `--help` of the chain and of
  each cab describes its options with the cabs' own `info`.
- Flagging (issue #448): SumThreshold's box filter takes a fixed-width path for blocks of 1-16 columns, the running
  sums in a `[f64; W]` array with constant-trip lane loops instead of an 8-lane block plus scalar remainder per row
  (56 % of flag and 67 % of calibrate box-filter calls on dev-smoke). Byte-identical: dev-smoke flag MS, all
  calibration tables, FITS and stores equal to main (two summaries differ in run metadata only). On dev-smoke (nash,
  shared 8 slots, 3 interleaved runs per arm, cut timing): flag user CPU 629.7 -> 595.1 s (-5.5 %), wall 104.7 ->
  99.2 s; calibrate user CPU 617.2 -> 592.4 s (-4.0 %), wall not resolved (`research/results/boxfilter-small/README.md`).
- Selfcal (issue #435): with `selfcal.solver_flags` on, the mad-flag pass is folded into the Sd solve. Each chunk's
  final solve hands its data and model, still in memory, to the flag rule, so the second read and second predict
  of the separate pass are gone (the pass stays as reference and fallback; the record gains `folded: true`).
  QuartiCal's `mad_flags` rule (`flags_quartical`) now runs in parallel, byte for byte the serial form (tested), and
  the excluded cells come from the core (`flag_residual_excluded`). The rule is shared, so the parallel kernel
  also runs in `calibrate.solver_flags` and in the flag stage's residual rule with `method: quartical` (not timed
  there). Byte-identical: FLAG, both rounds' gain stores and all 60 FITS equal to main on #65's cut and the smoke
  cut; dev-cal `differences: []`, dev-smoke only run metadata in two summaries. On #65's cut (nash, shared 16 slots,
  cut timing): pass 219 -> 14.6 s per round, whole run 2,766 -> 2,350 s (-15.0 %), CPU 15,321 -> 13,962 s, peak
  30.3 -> 30.7 GB; smoke cut 352 -> 307 s (`research/results/madflags-fold/README.md`).
- Apply (issue #441): the apply stage applies every target group that uses CASA tables, on disjoint fields, in one
  pass over the MS (`rang.applycal.applycal_groups`): per row chunk DATA and FLAG are read and the output column and
  FLAG written once for all groups, not once per group, and P's angle tables come from one metadata scan. Outputs are
  byte-identical (CORRECTED_DATA, FLAG, weights, `apply/summary.json`); groups sharing a field or with a complex
  (QuartiCal) term keep one pass per group. With `data.processes` above 1 the summary's `chunking.tasks["apply-casa"]`
  is one task per chunk instead of one per chunk per group, so that count halves on a two-group run. dev-smoke and
  dev-cal (`--stages calibrate apply`) `differences: []` in two rounds; gain-hash and output-hash gates pass. Apply
  stage, nash, shared 8 slots, cut timing: dev-smoke 74.4 / 54.1 -> 45.7 / 45.4 s, dev-cal 292.6 / 286.5 -> 272.8 /
  273.9 s, peak RSS unchanged (`research/results/apply-one-pass/README.md`). Why apply runs at about 1.2 cores (serial
  read, Python, kernel, write per chunk) is issue #450.
- Predict (issue #445): the lsm predict's channel recurrence adds a segment's last channels with constant lane
  indices, so the four phasor chains stay in registers; the thin-LTO build stored them to the stack on every
  iteration of the hot loop (the layout a PGO build found). Byte-identical: dev-cal `differences: []`; dev-smoke
  every flag, table, MS file and FITS image equal (2 run-metadata JSON differences); gain-hash and output-hash
  gates. dev-smoke calibrate CPU 710 -> 661 s user + system (-7.0 %, median of 3, every branch run below every main
  run; nash, shared 8 slots, cut timing), wall within the host's spread; dev-cal has no predict (frozen MODEL_DATA)
  (`research/cal-layout.md`).
- Tests (issue #444): the timing and process-tree tests that went red on loaded CI runners now assert on counts and
  CPU time, not wall time. GIL release (`tests/test_dask.py`): ticks of another thread inside the middle half of the
  kernel's run, with the switch interval raised so only a released GIL lets one in, repeated until 3 ticks (cap 5 s);
  a new control shows a call that holds the GIL (`sorted`) gets none. Pool threads
  (`tests/test_heavy_lock_threads.py`): each thread's own CPU time; exactly `slots` threads do at least 0.05 s and
  2 % of the pool's work (the child runs on, to 30 s, until a second thread has), now checked on CI too (the
  CPU-over-wall lower bound was skipped there). Git Bash and orphan jobs
  (`tests/test_heavy_lock_msys.py`): a hold's tree figure must be at least half the cores the burner itself got in
  the same window, the measurement repeated (up to 5) when the burner got under 0.1 core, instead of `> 0.4` cores;
  a pid file met mid-replace (`PermissionError`, empty read) is read again. 100 runs each on glacier, the tests pinned
  to 2 logical CPUs shared with 4 busy processes, failures before -> after: pool threads 100 -> 0, Git Bash job
  figures 142/300 -> 0/300, run inside a run 63 -> 0, process left behind 0 -> 0, GIL 0 -> 0 (the control 0/100);
  on WSL (Linux, 2 CPUs, 4 busy processes) the orphan test 66 -> 0. The GIL and threads controls fail as they should
  (a GIL-holding call gets 0 ticks; a pool of 1 or 4 threads gives 1 or 4 busy threads).
- MS reader (issue #439): the tiled reader no longer takes a zero-filled `Vec` per tile. A read's output is allocated
  once at its size (was grown row by row), evicted tiles' buffers are read into again, strides and the column's tile
  offset are computed once per hypercube, and booleans decode straight into the cell; StandardStMan and
  IncrementalStMan reuse one bucket buffer per read, and the tiled writer keeps up to 64 written tiles' buffers for its
  next tile reads. No `unsafe`; a short read fails with the same message. Outputs byte-identical (gain-hash and
  output-hash gates; `tools/dev_bench.py` lists only the stages' `summary.json`, which hold the venv path and binary
  hash; `dev-cal` gives `differences: []`). Cut timings (nash, shared, 8 slots per arm, two runs of `dev-smoke` and
  `dev-img-3k`, one of `dev-cal`): flag's MS read 7.2-7.4 -> 3.1 s, GeMClean's read 66-86 -> 43-51 s on `dev-img-3k`,
  calibrate's read 228.6 -> 186.3 s on `dev-cal`; stage walls move within the host's spread. The `-reorder` heap case's peaks fall by
  93 MB on Linux; its Linux bound in `core/tests/gemclean_memory.rs` is re-frozen at 1.2 x the new peak (post hoc)
  (`research/results/reader-nozero/README.md`).
- Calibration apply (issue #446): no outputs change. Re-measured against CASA 6.7.6.14 applycal on a case shaped as the
  report (four solution intervals, flagged solutions per antenna, first and last interval, one receptor, per channel):
  rang's `linear` and `nearest` already equal CASA (G, B, G+B; 0 class-C failures, FLAG exact), and CASA does not
  skip a flagged solution in time. To interpolate over flagged solutions use the opt-in time mode `linearvalid`
  (since 0.6.0) on a pre-applied term (`calibrate.<primary|secondary>.terms[].interp`) or an applied table (`apply.targets[].interp`)
  (`research/interp-flagged.md`).
- GeMClean multiscale (issue #432): `find_maxima` skips an active scale's whole convolution when the scale's mask
  has no pixel inside its border (the automatic mask of a scale that has cleaned nothing): its peak search finds
  nothing whatever the map holds. The convolver is still reserved and the convolution counted, so the cache and the
  multiscale report are unchanged. Byte-identical: 16/16 S3 replay pairs (every FITS and the untimed report; no mask,
  FITS disc, `-fits-mask-scales`, `-auto-mask 5`, with and without each other, f64, without the Fourier resync) and
  the output-hash gate, and every FITS of dev-img-3k's image stage (2 runs per arm, nash). Empty-mask scales are 0.35 % of the per-scale `find_maxima` seconds on dev-img-3k and 0-1.6 %
  on S3 except `-auto-mask 5` alone (6.9 %), where `find_maxima` goes 5.32 -> 4.86 s (median of 5, glacier, shared 8
  slots, cut timing) (`research/results/multiscale-mask-scale-skip/README.md`).
- Flag (issue #174): with `data.processes: 1` (the default) the flag stage overlaps the MS read of block i+1 and the
  FLAG write of block i-1 with block i's kernel, which runs on one worker thread; every MS access stays on the main
  thread, the writes keep plan order, at most three blocks are held, and a failed read is raised in its turn. FLAG is
  byte-identical (unit tests against the serial loop; dev-smoke and dev-cal `differences: []`; 1, 8 and 16 threads).
  On `dev-cal --stages flag` with the page cache dropped (nash, shared, cut timing): 711-745 -> 603-610 s; peak RSS
  rises by one block read ahead (3.19 -> 5.15 GB, inside the 8 GB plan) (`research/results/flag-overlap/README.md`).
- Flag versions (issue #249): `flagversions.save` reads the MS's FLAG once per chunk, through one reader, and checks
  the version read back after its close against SHA-256 digests of the packed bits written, instead of reading the
  MS again; the version's bytes are unchanged (dev-cal's two saves 111-122 -> 99-100 s).
- Quick check (issue #429, `tools/check_all.py --quick`, docs/agents/check-and-ci.md): pytest runs the whole suite,
  as CI's `tests` job, instead of the test files the diff names (imaging-quick, 2026-12-09, went red in
  `tests/test_p9_selfcal_apply.py`'s whole-FITS comparisons, which the selection left out). On Windows a Linux
  leg follows: the test files that skip on Windows but run on CI's Linux runner (POSIX or `/proc` marks, the
  Linux-only `stimela-ninja` extra) and that the diff can affect, by import closure through `python/rang`, run in
  WSL on a mirror of the worktree (`~/Build/cache/rang-quick-linux`, CI's extras, incremental `maturin develop`);
  a missing import there fails the leg, and on glacier a missing WSL fails the check (run-hygiene's Stimela cab
  test, 2026-12-09, failed only on Linux). On a Rust diff the leg also runs CI's clippy for both crates on Linux
  (memlimit-71, 2026-12-03: a `cfg!(target_os = "linux")` constant assertion only Linux's clippy refused).
  `--linux auto|always|off`, `--wsl-distro`. Cargo steps of `rang.check`
  pass `--locked` as CI does; an existing venv gets any extra added since it was made, and `dask-hpc` (CI's) joins
  the check's extras. Wall time on glacier (shared 4 slots, warm targets): 195 s before (13 test files selected) and
  413 s after (whole suite 251 s, Linux leg 23 s); a fresh worktree still spends about 20 min on its first Rust
  builds. Still CI-only: the Slurm tests, the Rust tests on Linux and the runner-load-dependent timing tests (issue
  #444).
- Receipts (issue #438): `rang-core` lists a directory argument and then reads each file's size and time (or
  content); a file that vanishes in between is now left out, and on Windows a file in the middle of a replace is
  read again for up to 2 s instead of failing. The MCP job file lives in `<run>/mcp/jobs/` and its runner replaces
  it through `<job>.json.tmp` while the run starts, so `rang-core run` under `rang-core mcp` could fail at start
  with FileNotFoundError on that `.tmp` (Windows CI run 48309930942; the cause was the walk, not two writers of one
  job file). The MCP plan fingerprint skips vanished files the same way. A stress test (a thread replacing a job
  file while the walk runs): 0/200 passes before the fix, 200/200 after; the stdio MCP test passed
  200/200 on both arms on glacier (the CI race did not reproduce locally).
- Calibration kernels (issue #414, `research/cal-kernel-fast.md`): the `delay_and_offset` (K, Sd) and `diag`
  (`diag_complex`, `phase`: G, Sp, Sa) solvers compute only the parallel hands of each cell instead of 2x2 products
  with the zeros and ones of `diag(g)` and the identity, in the same operations and order, so every gain, flag and
  table is bit-identical. When a data, weight or model value is not finite, or a gain is outside
  `1e-20 <= |g|^2 <= 1e20`, the 2x2 kernels run as before (also in streamed solves, `diag_stream`). On #65's cut
  (one selfcal round, nash, shared host, single runs) the Sd kernel takes 119 s instead of 162 s, with the gain
  store, images and applied MS byte-identical; dev-cal and dev-smoke are byte-identical too. #414's second step (a phasor
  recurrence for the gains) was not made: the kernels are 9 % of that selfcal and 0.5 % of dev-cal's calibrate.
- Calibrate (issue #80): Df's gauge-model averages (`cal_chunks._load_averaged`, research/df-gauge.md) are summed
  in the core (`rang._core.cal_average_accumulate_gauge`), in parallel over averaged rows, in `np.add.reduceat`'s
  order, so the sums are NumPy's bit for bit (tests over 1 to 350 rows per segment, skipped rows, XX used with YY
  flagged). Tolerance: none for finite models; a NaN or infinite model under a flag gives NaN in the same cells, and
  only the sign bit of such a NaN may differ from NumPy's (it does not reach a solution: the gauge test reads the
  ratio's value, not its sign). On `dev-cal` (nash, shared 8 slots, cut timing): Df 287-300 -> 108-113 s, calibrate
  1,463-1,474 -> 1,269-1,276 s, and `differences: []` against main in both run pairs
  (`research/results/df-core/README.md`).
- Calibrate (issue #92): Xf and Df take `skip_filled_b: true` (off by default; the stage hash is unchanged when it is
  not given), which flags their solutions in the channels where a pre-applied B is interpolated rather than solved:
  a flagged solution of a receptor that has an unflagged one (the apply bridges it in frequency, as CASA's
  `applycal`), or a channel B's `fillgaps` filled. The step records `skip_filled_b` (B tables, channels, newly
  flagged parameters). KCROSS: see below. On `dev-cal` with it on: B is interpolated in 230 of 1,024 channels
  (0-64, 712-802, 905-922, 933-937, 973-1023); Xf and Df are flagged in all of them. K, G, B, Gsec, F, Gpol and
  KCROSS are byte-identical. Xf changes only in those channels (flags only). Df's flags change only there. Its values
  in 146 other channels move by at most 1.7e-8 (float32 rounding through the pre-applied Xf)
  (`research/results/df-core/README.md`).
- Calibrate (issue #92, follow-up): KCROSS takes `skip_filled_b: true` too (opt-in, off by default, byte-identical
  when off: dev-cal `differences: []` against main). Unlike Xf and Df, it flags B's interpolated channels in
  KCROSS's data before the delay fit, so the delay and every Xf channel move. With the option on any term, B writes
  `<B>.filled.json` (the channels) beside its table; off, the run directory is unchanged. UHF gate tables against
  CASA 6.7.6.14 with Xf and Df on (table level, KCROSS off): run D Xf phase p95 10.67 -> 0.517 deg, median 0.179 ->
  0.156 deg, 88 % of compared channels kept (outcome A of the frozen rule); held-out run H p95 5.33 -> 2.10 deg,
  median 0.695 -> 0.587 deg (outcome C; the rest of H's miss is in channels B solved, issue #458); the Df row met in
  every arm. No kept Xf value changes: the option removes solutions no B supports. On dev-cal, KCROSS on moves its
  delay by 6 ps and Xf by up to 0.86 deg (descriptive, no CASA arm) (`research/skip-filled-b.md`).
- Heavy lock (`tools/heavy_lock.py`, `research/lock-backfill.md`, `research/lock-lend.md`): on Windows a process
  that `OpenProcess` refuses with access denied (another user's, an elevated one, or a restricted caller) counts as
  alive, so its ticket and hold are no longer swept as dead. `status` removes nothing and shows, per waiting ticket,
  what the lock decides now, and each lending gate's room. Past a head's drain limit a shared ticket may still
  start ("fill") into room the head can never use, so a memory-bound head no longer idles the host (nash: 20-28 of
  44 slots for 40+ min); the head still starts once the holds that ran before its drain have ended. Holds lend
  against their peak of 5-minute means instead of 1-minute means (bursty 8-16 slot holds averaging 1-7 cores lent
  0), and borrowed holds lend once measured. Memory is never lent; a single exclusive job is unchanged.
- Checks (issue #423): `tests/test_metamorphic.py`, metamorphic physics tests that need no oracle, run in every
  quick check (`ALWAYS_QUICK` in `tools/check_all.py`) and in CI on Linux and Windows, in under a second: adjointness
  of degridding and gridding (exact gridder 2D, w-planes, flipped and shifted, f64 and f32; the w-stacking gridder
  against a direct Fourier sum), the RIME phase gauge of `apply_jones` (common and per antenna), feed-angle
  equivariance of P (Stokes Q, U turn by 2a; inverse and composition), Fourier shift equivariance of
  `predict_components` and `dirty2vis`, conjugation and baseline-swap symmetry, and a Hermitian PSF. Each tolerance
  is derived in the test; 18 `mutation` tests apply a seeded defect (sign flip, missing conjugate, transposed antenna
  index, wrong shift sign, off-by-one centre) by monkeypatch and require each check to fail by at least 100 times its
  tolerance. Library behaviour is unchanged.
- GeMClean multiscale (issue #412): under a mask (`-auto-mask`, `-fits-mask`, `-fits-mask-scales`), `find_maxima`
  skips the inverse row transforms of each scale's convolution for row pairs its masked peak scan never reads (no
  mask pixel inside the scale's border); the rows are found once per scale and mask state. Outputs are
  byte-identical: 20/20 S3 replay pairs (4096², 4 channels, 3 cycles; no mask, `-auto-mask 5`, a FITS disc with and
  without `-fits-mask-scales`; both resyncs and precisions; model and residual FITS and the multiscale report's
  per-scale components and counts) and the `dev-img-3k` image stage (D's settings, `-auto-mask 5`; every FITS
  equal). `find_maxima`, medians on S3 (glacier, shared 8 slots, `-j 8`, a small cut): FITS disc 52.4 → 45.0 s
  (−14 %), `-fits-mask-scales` 8.2 → 6.8 s (−17 %), `-auto-mask 5` 5.5 → 5.6 s (f32, within the noise) and
  −5 to −11 % on the single f64 and per-loop-resync runs; with no mask the code path is main's (5.0 → 4.5 s, noise).
  `dev-img-3k` (nash, shared 8 slots, `--threads 8`, two runs per arm, main-1 in an earlier hold): `find_maxima`
  117.3 / 123.0 → 104.9 / 100.8 s (−14 %), image stage 1064.9 / 1073.0 → 1071.6 / 1056.8 s (unchanged within noise). The forward and column passes
  still run in full, so the gain is bounded by the inverse-row share; skipping a scale whose mask is empty is #432.
- Selfcal (`research/selfcal-madflags.md`): `selfcal.solver_flags` (`mode: off | quartical`, `sigma`,
  `global_sigma`, both 10) runs QuartiCal 0.2.7's `mad_flags` rule once after each Sd solve, on the residual per
  solution interval, and ORs the new flags into FLAG before the apply. This is CARACal's madmax
  (`flag_madmax: true`, `madmax_flag_thr [0, 10]`). Off by default: without the key, or with `off`, outputs and
  the selfcal stage hash are unchanged. Only Sd terms take the pass. On #65's cut it flags the same cells as
  QuartiCal 0.2.7 (Jaccard 0.992), and the final image matches QuartiCal's gains and flags to a few µJy per source;
  the frozen reading is "partial" (`research/selfcal-madflags.md`).
- Checks (issues #367, #390, `research/determinism-matrix.md`): a new `output-hashes` step in the full and quick
  checks (`tools/output_hash_gate.py`, 20-32 s) runs A1 small through generate, flag, calibrate, apply, image and one
  selfcal round and compares 215 hashes of canonical content (MS columns, calibration table columns, selfcal gains,
  FITS pixels and headers without volatile cards) with this platform's reference in
  `tests/data/output-hashes/a1-small.json` (Windows and Linux recorded; other platforms skip). An intended change of
  outputs records the new reference with `--update` in the same commit. `tools/determinism_matrix.py` measured every
  stage at 1, 4, 8 and 16 threads and 1 and 2 processes on Windows and Linux: bit-identical everywhere.
- Calibrate (issue #312): every term records its seconds split into read, prepare, solve and write, and its MS I/O
  counts, in the calibrate summary and the log (`rang-core watch` shows the running term). On dev-cal (nash, shared
  host) the split is read 488, prepare 588, solve 123, write 51 s; outputs are unchanged.
- Calibrate (issue #78): the calibrator fields' columns are read once per run into a scratch cache beside the MS and
  served from it to every later term (`RANG_FIELD_CACHE=0` turns it off). Outputs are byte-identical; no wall-time
  gain shown on a shared host (dev-cal calibrate 1,417 -> 1,454 s, single runs).
- Calibrate (issue #79): FLAG and FLAG_ROW writes of the cached fields are held and written once at the end of the run.
  Outputs are byte-identical (dev-cal `differences: []`); no wall-time claim (see #78).
- Apply (issue #85): a new output column is written once, without first copying DATA into it, and rows that get
  overwritten are not read. Outputs are byte-identical; apply's peak RSS on dev-smoke 5.47 -> 4.55 GB.
- `rang-core config check` ([#323](https://github.com/gijzelaerr/rang-core/issues/323)): refuses, with or without
  an MS, a missing `flag.strategy` (when flag runs), A-term `strategy` (else `flag.strategy`, when calibrate runs)
  and FITS mask (`image.fits_mask`, selfcal `cleanmask_method` paths; before, masks were checked only with an MS),
  and a strategy the flag stage could not run: a line the parser refuses, a step without a task or with an unknown
  one, unused or bad keywords, named by step. Before, these failed at the stage start, after earlier stages ran.
  `examples/gc-mosaic/rcw41.yaml` and `tests/data/w2/e2b.yaml` named a strategy beside them that was not in the
  repository: CARACal's `mk_rfi_flagging_calibrator_fields_firstpass.yaml` (the copy beside
  `research/results/e2-acceptance-scripts/e2b.yaml`) is now there, so the tutorial's `config check` passes. Of the
  170 in-repo configurations, 90 passed `config check` without an MS before and 43 now; `core_config.validate` is
  unchanged (113 of 170). The 47 newly refused are archived run configurations under `research/results` whose
  strategy was not archived beside them (as 23 already were for an unarchived sky model); they are left refused.
- `rang-core config check CONFIG MS` and `run` ([#322](https://github.com/gijzelaerr/rang-core/issues/322)): refuse
  an explicit reference antenna (`calibrate.refant`, a term's `refant`, `selfcal.refant`) that is not in the
  ANTENNA table, a name not among the names or an index out of range, before anything is written. Before,
  `refant: m999` passed and calibrate died with a traceback after flag. Not done: the warning for a first refant
  flagged in more than half the calibrator rows.
- `rang-core run` and the single stages ([#274](https://github.com/gijzelaerr/rang-core/issues/274)): each stage
  records the SHA-256 of the input files it reads (`flag.strategy`, A-term strategies, `calibrate.model.lsm`, FITS
  masks, without those with `{field}`; size and modification time above 1 GiB) as `inputs` in `state.json`; a finished stage whose files changed
  is refused as a changed configuration is, until forced. Stage hashes (`config_sha256`) are unchanged for every
  configuration: the digests are compared beside them, not hashed in. A stage finished before this change has no
  record: the flag stage compares its summary's `strategy_sha256` (a mismatch refuses), and every such stage then
  adopts the files as they are.
- `rang-core run` and the single stages ([#272](https://github.com/gijzelaerr/rang-core/issues/272)): each stage
  records the code that made it (`code`: rang-core version, `git describe` of a checkout, the extension's
  SHA-256). Resuming with other code warns and keeps the stage, except where a release between the two versions
  changed that stage's outputs (`core_config.BEHAVIOUR_CHANGES`, from the CHANGELOG's Behaviour changes: 0.5.0
  calibrate, image, selfcal; 0.6.0 image, selfcal): such a stage is marked stale and runs again, as a stage after
  a rerun one does, and the stages after it follow; `--keep-stale-code` keeps it. A stage with no recorded code
  (made before this change) is kept without a warning. Add a row to the table in every release that changes
  outputs.
- GPU parity can no longer pass silently (issue #368): the Rust GPU tests write `GPU parity ran: <adapter>` or
  `GPU parity not run: <reason>` past libtest's capture, `rang-core check` prints `GPU parity: ...` from those lines
  (and keeps it in `--json`), says `not run (core-test-gpu not selected)` when the step is left out, and on GPU hosts
  (`GPU_HOSTS`: glacier) runs the step with the new `RANG_REQUIRE_GPU=1`, which turns a missing adapter or SHADER_F64
  into a failure. `tests/test_x2_gpu.py` honours the same variable. The f32 1e-4 limit is in `docs/limits.md`.
- GPU test bounds follow `research/x2-wgpu.md` (issue #389): named constants cite criterion 7's frozen 1e-12
  (criterion 4's 1e-10 is the comparator runs' bound), and a new test asserts all eight stats entries exactly on the
  unit input, where `psf_normalization` is bit-equal (it differs by 2-4e-16 only on the C, K and whole-array inputs).
- `tools/gpu_parity.py` and `docs/agents/gpu-parity.md` (issue #405): the GPU parity run for the GPU host. It books the
  GPU, runs the Rust GPU tests, `tests/test_x2_gpu.py` and the public fixture's f64 image against the CPU (1e-10 of
  the peak, counters exact) with `RANG_REQUIRE_GPU=1`, and writes a JSON record to `outputs/gpu-parity/`. No
  schedule is created; the page gives the weekly command for the owner to decide on.
- Lightcurve snapshots with `--gridder wstack` pad to the next size the GPU FFT takes (issue #400,
  `core_grid.gpu_padding`) on both devices, instead of the GPU refusing: 2048² pads to 2464, not 2460. GPU against
  CPU 5.6e-16 of the peak (bound 1e-6); 2.1 s against 8.5 s per snapshot (small synthetic cut, glacier, 4 threads).
  Sizes the GPU already took (2000² → 2400) are unchanged. The CPU w-stacking image at 2048² moves by 7.7e-3 of the
  peak (1.6e-4 in the inner half) from the padding change; the default gridder (wgrid) is untouched.
- Calibrate (follow-up to #76, #77): the configuration check refuses a `calibrate.model` key the chosen source
  would ignore (such as `standard` with `source: manual` or `lsm`, `flux_jy` with `setjy`, a non-default `column`
  with any source but `column`), naming the source that reads it and the keys this source takes; and a missing
  `calibrate.model.lsm` file, with or without `--ms`, before a run starts. Stage hashes are unchanged.
- Calibrate (issue #41, closed null): the DL4a gain-solve warm start is removed (`diag::solve_from`, the `start=`
  argument of `cal_gain_solve` and `cal_selfcal.solve`); no pipeline path passed one, so results are unchanged.
- GeMClean (issue #32): the `-reorder` memory test now fails if beam exteriors stay resident during the PSF builds
  (the heap after the builds may grow by less than the later beams' exteriors); the overall peak bound, set by the
  read's chunk buffers, could not see them.
- GeMClean (issue #65, `research/flux-gap-65.md` follow-up 2): `-padding <f>` (WSClean's flag) sizes the imaging
  weight grid, and so the uv cell of uniform and Briggs weighting. GeMClean pads no image, because its gridder is exact.
  The default, 1.2, is unchanged and byte-identical. WSClean sizes its weight grid from the padded image, so an
  argv with `-padding 1.3` gave a different weighting in GeMClean. That was the whole imager part of #65's Q3 flux gap
  (GeMClean with `-padding 1.3` against WSClean: median flux ratio 1.0003, equal rms). Pipelines can pass it through
  `image.extra_args`.
- gemclean: the FITS headers carry the observation keys WSClean 3.7 writes from the MS: `TELESCOP`, `OBSERVER`,
  `OBJECT` (the field's name), `DATE-OBS` (the main table's first `TIME`, cut to 0.1 s, as WSClean writes it
  whatever field is imaged), `WSCFIELD`, `WSCWEIGH`, `WSCGAIN` and `WSCMGAIN`; plus `MJD-OBS` and
  `RADESYS` (`FK5` for a J2000 `PHASE_DIR`, `ICRS` for ICRS), which WSClean does not write. Primary-beam tools,
  CARTA and astropy now read telescope, time and frame without header edits. A key the input does not give is left
  out; a store read through the extension gets the time only. WSClean's `HISTORY` (the command line) and
  `WSCDATAC` (the column read) are not written, so runs in two directories, and a selfcal round's gains applied at
  read against the corrected column, still write the same bytes. Pixel data are byte-identical to before (29
  files on the single, joined-channel and polarisation paths, nash); the keys match WSClean 3.7's on dev-smoke.
- gemclean `-help`: the `-reorder` / `-temp-dir` block is one entry each again (four lines of `-reorder` had
  slipped under a duplicated `-temp-dir`), and the `-fit-spectral-log-pol` refusal lost a run of stray spaces.
- gemclean: `-super-weight <f>`, `-weighting-rank-filter <level>` and `-weighting-rank-filter-size <n>`, with
  WSClean's names, semantics and defaults (1, 3, 16; a level below 1 switches the filter off). They were
  implemented in the weight grid but fixed at the defaults. Without the flags images are byte-identical (dirty and
  PSF data on dev-smoke). Against WSClean 3.7 on dev-smoke field 3 (1,536² × 6″, Briggs 0, dirty and PSF):
  `-super-weight 2` and `0.5`, rank filter 0, and rank filter 1.5 over 8 cells agree to 2.5-4.0e-6 of the dirty
  peak and 7.9-8.0e-6 of the PSF's, as the defaults do (3.4e-6, 7.9e-6), with `WSCNVIS` equal and `WSCIMGWG`
  within 2.4e-12 (`research/results/imaging-quick/weights-oracle.json`).

### Known limitations

- GeMClean `-multiscale` runs its minor loop in f32 by default (since 0.6.0, 172c1ce3). On a real field this moves
  a deep model by about 0.2 %: DD7's deep run on the rebuilt DD16 subset gives 65.9103 Jy against 65.7713 Jy with
  f64 (issue #531). The difference is the intended precision change, not a regression (bisected on #531).
  `-multiscale-double` (in a run: `image.extra_args: ["-multiscale-double"]`) reproduces the f64 result to the
  last digit (65.77130901579646 Jy, 84,377 components). Use it where a result must match an earlier f64 record or
  above a dynamic range of about 1e4.

## 0.6.0 (2026-12-09)

0.6.0 reads S band, makes GeMClean's multiscale imaging 0.52-0.62 × v0.5.0's time on the dev
fixtures, adds Stokes V light curves, a Dask executor, an MSv2 ↔ MSv4 converter and a Stimela
Ninja recipe, and per-term scan and time-range selection in calibrate. **S band runs; not
validated** ([#18](https://github.com/gijzelaerr/rang-core/issues/18)): both blocks, S0 and S1
(1750-2844 MHz), read B by `research/sband-gate.md` section 9; three rows not met (Known
limitations); S2-S4 not covered. UHF ([#11](https://github.com/gijzelaerr/rang-core/issues/11))
stays not validated: every row of H is read and four 3b rows miss. Gate 3c on native data
([#7](https://github.com/gijzelaerr/rang-core/issues/7)) stays a known limitation. No learned stage
has passed its gates; F8 ships nothing. Full-size timings are not measured for this release.

### Highlights

- **Faster imaging** (`research/speed-v050-v060.md`; nash, shared host, 8 threads, medians, dev
  fixtures, not full-size): image stage 0.62 × v0.5.0 on dev-smoke and on dev-img-3k (3,072², 8
  channels; 2,142 → 1,328 s), 0.52 × with the f32 minor loop that is now the default (1,105 s, peak
  25.1 → 17.8 GiB); selfcal 0.79 ×; dev-smoke chain 0.87 ×; calibrate 1.01 × and byte-identical.
  Flag, calibrate and apply outputs are byte-identical to v0.5.0; deconvolved images differ by at
  most 2e-4 σ (rounding: Fourier resync, f32 loop). Full-size timings, promised in 0.5.0 for this
  release, are still not measured.
- **The Sd solve per antenna** (`research/sd-parallel.md`): selfcal's delay_offset solve 4,429 →
  1,015 s (4.4 ×), selfcal 5,632 → 2,106 s (2.7 ×) on #65's cut (nash, shared, one round),
  byte-identical.
- **S band runs; not validated ([#18](https://github.com/gijzelaerr/rang-core/issues/18))**: S0
  1747682474 and S1 1680455600 against CASA 6.7.6, Tricolour 0.2.1 and WSClean 3.7. Gates 1, 2a,
  2b met on both; 3b (K, KCROSS, Xf, Df, Gpol, composites), 3c compact, secondary, target and
  self-calibration rows met. Held out, all three primary scans: rang against CASA flux transfer
  ≤ 0.0034 %, leakage |Q|, |U|, |V|/I ≤ 0.049 % (limit 0.3 %, rang within 1.2 × CASA); S1's
  flux transfer against the model −0.17 to −1.07 %. Three rows not met (Known limitations).
  Outcome B; no fix taken on either block.
- **Stokes V light curves ([#62](https://github.com/gijzelaerr/rang-core/issues/62))**:
  `rang-core lightcurve --stokes V`; held-out snapshots within 5.6e-7 of the peak of WSClean 3.7
  (bound 1e-5), dynamic-spectrum cells within 2.2e-6 σ, V bias ≤ 0.094 σ; 1.00-1.13 × an I run.
- **GeMClean joined-IQUV memory ([#32](https://github.com/gijzelaerr/rang-core/issues/32))**:
  2,048² IQUV × 8 joined, Linux peak RSS 7.28 → 3.25 GB on E2-N J1331+3030 (2.31 × WSClean 3.7's,
  was 5.16 ×), wall 1.05 ×, FITS byte-identical.
- **Dask executor ([#4](https://github.com/gijzelaerr/rang-core/issues/4))**, experimental:
  `data.executor: dask` on a LocalCluster, a running scheduler, Slurm or PBS; bit-identical to one
  process; 1.79 / 2.95 / 4.26 × at 2 / 4 / 8 workers on a small cut (nash, shared).
- **MSv2 ↔ MSv4 ([#5](https://github.com/gijzelaerr/rang-core/issues/5))**: `rang.msv4_convert`,
  round trip bit-identical on 13 of 13 cases, also on Windows.
- **Stimela Ninja ([#70](https://github.com/gijzelaerr/rang-core/issues/70))**:
  `recipes/rang_ninja.py` runs flag, calibrate, apply and image; bit-identical to the four commands
  by hand on A1 small.
- **Native weights ([#48](https://github.com/gijzelaerr/rang-core/issues/48))**:
  `data.write_weights` writes CASA's `initweights(wtmode='ones', dowtsp=True)`, bit-identical to CASA
  on S1-S3; off by default (unit weights +3.7 % noise on E2-N, −2.4 % on a UHF cut, bar 5 %).
- **Calibrate selection ([#74](https://github.com/gijzelaerr/rang-core/issues/74)-[#77](https://github.com/gijzelaerr/rang-core/issues/77))**:
  `scan:` and `timerange:` per term (CASA gaincal's selection, casacore semantics; `rang.cal_select`,
  clean-room, MIT); Xf at `solint: inf` combines scans; `config check` refuses unknown setjy
  standards and out-of-range models; `calibrate.model.extrapolate` opt-in.

### Behaviour changes

- GeMClean `-multiscale` runs its minor-loop convolutions in f32 (images, model and major cycles stay
  f64): 1.55 × and 4.9 GiB less at 4,800² × 6. Every multiscale image changes at rounding-control
  level. Above a dynamic range of about 1e4 use `-multiscale-double` (`image.extra_args:
  ["-multiscale-double"]`): on J1939−6342 (DR 1.7e5) the on-source f32 − f64 difference is 1.50-1.55 ×
  the f64 rounding control, at the frozen 1.5 × limit and taken as not met (`docs/limits.md`).
- GeMClean `-multiscale` resyncs as one Fourier product per channel: −16 % to −24 % wall time, images
  within 3e-4 σ; `-no-multiscale-fourier-resync` gives v0.5.0's images byte for byte.
- GeMClean refuses `-multiscale` runs with several output channels whose estimated peak exceeds
  `-memory-limit` (`data.memory_limit_gb`, default 8) before the first PSF ([#71](https://github.com/gijzelaerr/rang-core/issues/71)).
  6,144² needs about 19.4 GiB with 4 channels and 31.1 with 8: raise the limit.
- `selfcal.write_model` (default false): after `selfcal` the target's MODEL_DATA still holds
  calibrate's model.
- `selfcal.cleanmask_method: breizorro` is accepted from image 2 on (breizorro 0.2.0's mask, new keys
  `cleanmask_boxsize`, `cleanmask_dilate`, `cleanmask_fill_holes`).
- `rang-core mcp`: `--root` also bounds the MS named in a run's `state.json` and the log a job file
  names; the `gemclean` tool refuses an image prefix inside an MS and a `-model-column` not starting
  with `MODEL`.
- `selfcal.warm_start` is removed (measured null; `gemclean -start-model` stays as a research flag).
- Calibrate: an Xf term with `solint: inf` and no `combine` combines scans (CASA polcal, CARACal)
  ([#75](https://github.com/gijzelaerr/rang-core/issues/75)). Every configuration on record already
  writes `combine: scan` for Xf; `combine: ''` gives the per-scan solve.
- `config check` and configuration loading refuse an unknown `calibrate.model.standard` and, given
  an MS, a primary field not in the standard or channels outside the model's range, which the run
  refused only when writing the model ([#76](https://github.com/gijzelaerr/rang-core/issues/76)).
- Removed (closed as null, off by default, outputs without them unchanged): `gemclean
  -multiscale-bias-reference` and `-multiscale-point-cap`.

### Measured, nothing shipped

- F8 flagger ([#64](https://github.com/gijzelaerr/rang-core/issues/64), [#1](https://github.com/gijzelaerr/rang-core/issues/1)):
  F on validation for both classes. Calibrator step 1 on LUNO MAIN_7, R3 5.17-30.37 for the six arms
  against ≤ 1.35; targets F since 2026-12-04. No weights file; held-out sets unread.
- Warm-start selfcal (`research/selfcal-warm-start.md`): 0.67 × the stage time, deepest negative
  5.9 σ deeper (limit 1 σ). Null.
- Clean masks on ESO 137-006: breizorro mask before selfcal, rms 21.13 against 19.79 µJy
  (`research/eso137-masked-rerun.md`); four fixed final-image masks all worse than the automatic
  mask, residual rms inside 10′ 1.17-1.38 × (`research/wide-mask.md`); `-fits-mask-scales` residual
  rms 1.23 × (`research/mask-scales.md`). Null.
- Multiscale lattice, N7 (`research/coarse-scales.md`): rule 2 on ESO 137-006 fails for both
  lattices, on source 4.7 and 5.3 σ against 1.55 σ. Closed. Scale choice every loop: compact flux
  offset +17.8 → +12.0 µJy on D, short of the 25 % bar (`research/scale-choice.md`).
- Self-calibration strategies P3, P4, P6 (`research/selfcal-strategy.md`): all four arms fail as
  frozen on a 1,024-channel cut of D.
- P11 parallel deconvolution: 0.89 × and 1.21 × against a 2.0 × bar; P12 GPU convolutions 2.4-3.4 ×
  slower than the CPU at `-j 16`. Closed.
- `flag.calibrator_model: smooth` (`research/cal-avg-flag.md`): fails antenna-local RFI (recall minus
  chance 0.145 against native 0.388). Shipped as experimental, default `none`.
- tfcrop parity (#8, `research/v8d-tfcrop.md`): V8d closed as null; tfcrop stays refused.
- Robust gain solving (#20, `research/robust-solve-s0.md`): QuartiCal `solver.robust` 0.0054 pooled
  gain-product error against Tricolour's 0.0035. No port.
- Compact UHF beam ([#61](https://github.com/gijzelaerr/rang-core/issues/61), `research/beam-model-61.md`):
  held-out MSD 0.31 × JimBeam's at L and UHF against a 0.25 bar; code only, no coefficients
  (CC BY-NC holography); JimBeam stays the default.
- Obit MFImage as a second imaging oracle ([#73](https://github.com/gijzelaerr/rang-core/issues/73),
  `research/v5-obit.md` sections 11-12): on S1 (simulated) flux ≤ 0.03 % and α ≤ 0.008 against
  truth and both imagers, rms 1.74 ×, BMIN +53 %; on the ESO 137-006 pilot it disagreed on every
  frozen measure (flux 19 % median). Post hoc: Obit `Robust` R is Briggs (R + 0.70)/2, the
  weighting grid is facet-sized, plane 1 is the 1/σ² mean of the sub-bands, its beam fitter adds
  6.7 % to BMAJ; with matched settings peak flux agrees to 0.5 % median (2.3 % largest). Oracle use
  on real data only with those settings. GeMClean against WSClean: flux ≤ 0.51 %, α ≤ 0.094, rms
  0.997-0.998, beams equal; MFImage 7-32 × WSClean's wall time. `tools/oracles/obit/` builds it.
- Gate 3c simulation ([#7](https://github.com/gijzelaerr/rang-core/issues/7),
  `research/gate3c-attrib.md` section 11): on a 3,072² simulation from E2-N's own model the
  per-source GeMClean-WSClean difference does not follow E2-N's (Spearman 0.01, threshold 0.3);
  capping both at 6 scales cuts the pair difference 15 % only (0.65 → 0.55 %); both share about
  2.5 % scatter against truth, four times their disagreement. Not reproduced; the E2-N rerun at
  `-multiscale-max-scales 6` is not justified.
- pinpoint DD sources (`research/pinpoint-dd.md`): worse, P/C rms 11.28 and 3.04, rang tracks the
  oracle. Provenance checker (`research/provenance-check.md`): 11 of 41 planted errors found, not useful.

### Known limitations

- **S band runs; not validated ([#18](https://github.com/gijzelaerr/rang-core/issues/18))**: outcome B
  by `research/sband-gate.md` section 9 on both blocks. Not met:
  - 3a against Tricolour 0.2.1, development: S0 460 of 4.33e9 cells (458 Tricolour only), S1 46 of
    2.18e9 (45 rang only);
  - 3c dirty L∞ against WSClean 3.7: S0 6.4e-4, S1 5.35e-4, against ≤ 1e-6 (maxima outside the inner
    field; compact rows met);
  - S0 held-out flux transfer on scan 35: +2.05, +2.08, +2.28 % in the 2250-2550 MHz bins against 2 %
    (scan 17 met, +1.11 to +1.93 %; S1's scan 43 met, −0.17 to −1.07 %); the excess rises with
    frequency and with time from the calibrator.
  - Every other gated row met on both blocks; S2-S4 not covered by any block; CARACal S arm not run
    (no script). The band warning stays.
- **UHF not validated ([#11](https://github.com/gijzelaerr/rang-core/issues/11))**: every row of H read
  (2026-12-04). Not met on H: gate 1 as scored; 2b applycal (1 of 5.96e9 cells over class C); 3b K,
  Xf and both composites (as on D); 3c dirty L∞ 3.55e-4 and compact scatter 1.23 %; J1605−1734 χ in
  four bins and I 2.91 % in one; 3C 286 χ 0.769° in one bin; target compact scatter 2.13 %. Gate 4
  waits for H's CARACal arm.
- **F8 flagger not shipped** (outcome F, above). The classical flagger stays the default.
- **Gate 3c on E2-N ([#7](https://github.com/gijzelaerr/rang-core/issues/7))**: GeMClean against
  WSClean 3.7 scatter 1.20 % (limit 1.0 %), excess 1.00 % (limit 0.5 %); the component cap is not the
  cause and no stratum carries the excess. A simulation from E2-N's own model does not reproduce the
  per-source difference (Spearman 0.01 against ≥ 0.3); capping both imagers at 6 scales cuts it
  15 % only; both share about 2.5 % error against truth, four times their disagreement
  (`research/gate3c-attrib.md` section 11). Stays a limitation; the `-multiscale-max-scales 6` rerun
  is not justified.
- **Self-calibration against CARACal ([#65](https://github.com/gijzelaerr/rang-core/issues/65))**: one
  round at tier 2 is a LOSS on quality by the frozen rule (Q3 source-flux median R/O 1.038 outside
  2 %; post hoc the aperture method, peak ratio 1.002); speed indicatively 3.6 × slower than
  WSClean + QuartiCal at 0.49 × memory before the parallel Sd solve, about 1.4 × projected after.
  Flux gap diagnosed, not closed (`research/flux-gap-65.md`): about 0.4 % is calibration (missing
  madmax flags), 2.2-2.7 % an imager effect (GeMClean's annulus level 3-4 beams around sources
  lower than WSClean's), cause open, a follow-up running. Tier-1 timing not measured; it waits for
  the selfcal speed-up.
- **GeMClean crash at 128 threads ([#57](https://github.com/gijzelaerr/rang-core/issues/57))**: not
  reproduced; worker stacks raised to 64 MiB on the measured cause; a latent truncation of the
  visibility order past 2^32 − 1 is fixed (not reachable at #57's shape). Cause still open, waits for
  the reporter's backtrace. Calibration and flagging pools keep 2 MiB stacks.
- **f32 multiscale above DR 1e4**: see Behaviour changes; extended sources above 1e5 untested.
- **Dynamic range on ESO 137-006** is set by negative CLEAN components (model −8.2 Jy against +74.4 Jy;
  the ten deepest restored negatives, −10 to −37 σ, are negative components).
- **Calibrator scan edges**: 60 s K1/G1 solutions flagged at scan edges plus linear interpolation lost
  15 of 61 antennas on the ESO 137-006 target; Tricolour flagged 96 % of the 8 ×-averaged
  calibrators. Default fix open; `linearvalid` interpolation is opt-in.
- **Stokes V real data ([#62](https://github.com/gijzelaerr/rang-core/issues/62))**: step 2 (TRON IV)
  frozen, not read.
- **DD calibration ([#15](https://github.com/gijzelaerr/rang-core/issues/15))** is library-only; facet
  flux against RACS not claimed ([#66](https://github.com/gijzelaerr/rang-core/issues/66): broad
  sources need RACS image tiles).
- **Dask**: PBS and real multi-node sites untested; katbeam has no S-band model (refused).
- **Calibrate selection**: a multi-field term whose selection empties one field is an error (CASA
  solves the rest); F with a selection is untested on its own.
- **Compact UHF beam ([#61](https://github.com/gijzelaerr/rang-core/issues/61))**: no coefficients
  ship until the CC BY-NC licence of derived products is decided.
- **Stimela Ninja ([#70](https://github.com/gijzelaerr/rang-core/issues/70))**: not on Windows;
  pull request #72 (YAML cabs, measured resume) is open.
- **Full-size timings**: not measured for this release; every timing above is on cuts or dev
  fixtures.

### Issues

From `gh issue list --milestone v0.6.0 --state all` on 2026-12-09. Open issues are moved or closed at the
tag, as each outcome says.

| # | Title | State | Outcome |
| --- | --- | --- | --- |
| [1](https://github.com/gijzelaerr/rang-core/issues/1) | Fast supervised flagger (F2): result, and a question on labels | open | F7 and F8 outcome F; nothing ships. Proposed: move to v0.8.0 with the learned stages (#44-#46) |
| [7](https://github.com/gijzelaerr/rang-core/issues/7) | Native MeerKAT data (E2-N) | open | gate 3c a recorded limit: scatter 1.20 %, excess 1.00 %; simulation does not reproduce it. Done-when met as a recorded limit: close |
| [9](https://github.com/gijzelaerr/rang-core/issues/9) | Time series P1: residual snapshot light curves | closed | met under protocol 3 (shipped in 0.5.0) |
| [11](https://github.com/gijzelaerr/rang-core/issues/11) | UHF band | open | every row of D and H read, not met (not validated); gate 4 waits for H's CARACal arm. Proposed: move to v0.7.0 for gate 4 |
| [15](https://github.com/gijzelaerr/rang-core/issues/15) | Direction-dependent calibration and facets | open | DD16 at oracle level on ESO 137-006 (ρ 0.994, 0.997); library only. Done-when met: close |
| [18](https://github.com/gijzelaerr/rang-core/issues/18) | S band | open | outcome B on S0 and S1 (three rows not met); CARACal S arm not run, S2-S4 not covered. Proposed: move to v0.7.0 for the CARACal arm |
| [48](https://github.com/gijzelaerr/rang-core/issues/48) | Native L0 weights | closed | `data.write_weights`, bit-identical to CASA; off by default |
| [49](https://github.com/gijzelaerr/rang-core/issues/49) | Self-cal input-column copy | closed | round 1's apply 2.53 % of selfcal; excess over round 2 0.86 % |
| [57](https://github.com/gijzelaerr/rang-core/issues/57) | gemclean segfault on a 10.6 h track | open | not reproduced; 64 MiB worker stacks; 2^32 order fix; waits for the reporter. Proposed: move to v0.7.0 |
| [59](https://github.com/gijzelaerr/rang-core/issues/59) | MeerKAT known-RFI preset | closed | `flag.known_rfi: meerkat_l`, off by default (0.5.0) |
| [61](https://github.com/gijzelaerr/rang-core/issues/61) | Compact UHF beam model | open | PARTIAL: 0.31 × JimBeam's MSD against 0.25; code only; licence decision open. Proposed: move to v0.8.0 |
| [62](https://github.com/gijzelaerr/rang-core/issues/62) | Stokes V light curves | open | step 1 met; step 2 (TRON IV) frozen, not read. Proposed: move to v0.7.0 |
| [64](https://github.com/gijzelaerr/rang-core/issues/64) | F8 fast supervised flagger | closed | F on validation, both classes |
| [66](https://github.com/gijzelaerr/rang-core/issues/66) | DD facet flux against RACS | closed | partly separated; broad sources need RACS tiles |
| [70](https://github.com/gijzelaerr/rang-core/issues/70) | Stimela Ninja recipe | open | recipe on main; closes when pull request #72 merges. Proposed: move to v0.7.0 |
| [71](https://github.com/gijzelaerr/rang-core/issues/71) | `-memory-limit` for multiscale with several channels | closed | checked before the first PSF; peaks lower, FITS byte-identical |
| [74](https://github.com/gijzelaerr/rang-core/issues/74) | calibrate: scan or time-range selection per term | closed | `scan:` and `timerange:` per term; `rang.cal_select` clean-room, MIT |
| [75](https://github.com/gijzelaerr/rang-core/issues/75) | calibrate: combine scan by default for KCROSS and Xf at solint inf | closed | Xf combines scans; KCROSS stays per scan (how-to recommends `combine: scan`) |
| [76](https://github.com/gijzelaerr/rang-core/issues/76) | config check: catch unknown setjy standard | closed | refused at the check, with the MS-dependent model checks |
| [77](https://github.com/gijzelaerr/rang-core/issues/77) | calibrate: opt-in extrapolate key on setjy models | closed | `calibrate.model.extrapolate`, off by default, recorded in the receipt |

Progressed on other milestones: #4 (Dask executor), #5 (MSv2 ↔ MSv4 converter), #8 (tfcrop null),
#19 (SIGPROC reader), #20 (proposals ranked, robust-solve stage 0), #27 (MCP audit, agent benchmark),
#32 (IQUV memory 2.31 × WSClean), #65 (selfcal against CARACal, LOSS at tier 2, flux gap diagnosed),
#73 (MFImage oracle, matched settings). Closed off the milestone: #68 (not P10), #69 (PRESTO 6.4.0
Dockerfile).

### Changes since 0.5.0

#### MeerKAT bands and beams

- katbeam by band: `rang.beams.load_katbeam`, `rang.beam_holography.KatBeam` and `examples/gc-mosaic/gc_mosaic.py`
  (`--band`) take katbeam's model for the MeerKAT band (`rang.meerkat.katbeam_model`): `MKAT-AA-UHF-JIM-2020` for UHF
  channels, `MKAT-AA-L-JIM-2020` for L, chosen from the channel frequencies (L inside the 856-1088 MHz overlap) or
  given with `band=`; S band and channels spanning bands are refused (katbeam 0.1 has no S-band model). Without a
  band or frequencies the model is L's, as before; L outputs are byte-identical.
- `rang.beam_compact` (#61, `research/beam-model-61.md`): fits a scaled-and-shifted base beam to array-average
  holography. Code only; no fitted coefficients ship (CC BY-NC data). JimBeam stays the default.

#### Flagging

- `flag.calibrator_model: smooth` (experimental, default `none`; `research/cal-avg-flag.md`): on the calibrator
  fields the strategy flags the visibilities minus a per-baseline smooth model a(t) S(f). Measured without a pass:
  it loses antenna-local RFI (recall minus chance 0.145 against native 0.388).
- `rang.tfcrop` reference updated from V8d's probes (quadratic first fit, cumulative mask, two cubic fits); still
  behind `ENABLED`, `flag` refuses tfcrop (`research/v8d-tfcrop.md`, closed as null).

#### Calibration and self-calibration

- **Behaviour change:** `selfcal.write_model` (default false): the rounds' models are predicted in memory
  inside the solve, so after `selfcal` the target's MODEL_DATA still holds calibrate's model. Selfcal
  stage −7 % with one round and −16 % with two on dev-smoke.
- `selfcal.apply_in_imager` (off by default): rounds before the last write FLAG only, and the next round's
  image applies the gains as it reads. About 1 s on dev-smoke with two rounds.
- Clean masks (`research/breizorro-mask.md`): `rang.mask` and `rang-core mask IMAGE` make breizorro 0.2.0's mask of a
  restored image (the same pixels on the test image; NumPy and astropy only), with breizorro's option names; region
  files, the catalogue, the GUI and `--sum-peak` are not ported. **Behaviour change:** `selfcal.cleanmask_method:
  breizorro` is no longer refused from image 2 on: the mask is made from the image before at `cleanmask_thr`, with the
  new keys `cleanmask_boxsize`, `cleanmask_dilate` and `cleanmask_fill_holes`. Other runs are unchanged.
- Time interpolation `linearvalid` for `apply.targets[].interp` and pre-applied tables (`research/calinterp-edge.md`;
  not a CASA mode): linear over each antenna's unflagged solutions, flagged only where none is unflagged. `linear`
  is unchanged and stays the default; it flags a sample where either solution around it is flagged, as CASA
  6.7.6.14's `applycal` does.
- `data.write_weights` (off by default; needs `data.weights: uniform`; #48, `research/calwt-48.md`): the apply stage first
  writes WEIGHT, SIGMA and WEIGHT_SPECTRUM = 1 on every row, as CASA `initweights(wtmode='ones', dowtsp=True)` and
  CARACal's `prep.specweights: uniform`, so tools that read the MS afterwards see the weights rang used. CASA removes
  SIGMA_SPECTRUM; rang sets it to 1. The original weights are not kept.
- The delay_offset solve (selfcal's Sd, calibrate's K with offset) runs one task per antenna within an interval and
  adds cells in the old order (`research/sd-parallel.md`): byte-identical (dev-smoke, dev-cal, dev-smoke-sky, 82
  selfcal files and the MS on #65's cut); Sd 4,429 → 1,015 s, selfcal 5,632 → 2,106 s at 42.96 GB peak (nash,
  shared 16-slot holds, one round).
- Plain K (`kind="delay"`) also splits per antenna within an interval, and SIGMA weights are computed once per row
  (`research/k-parallel.md`): byte-identical; dev-cal's calibrate stage about 10 % faster (1,665-1,863 → 1,493-1,511 s,
  nash, shared); the K kernel 2.1 × at 8 threads on 2 intervals, at about 1.8 × the CPU time. With as many intervals
  as threads it can be slower than before (not measured).
- Calibrate (#74, `research/cal-select.md`): every K, G, B, F, Gpol, KCROSS, Xf and Df term takes optional `scan:`
  (such as `"21"`, `"17,21~23"` or a list) and `timerange:` (such as `"2026/03/01/20:10:00~20:40:00"` or
  `"20:10:00+00:30:00"`; quote both in YAML), CASA gaincal's selection with casacore's semantics in a documented
  subset (other forms are configuration errors), restricting the rows that term solves on within `data.scans`;
  applying the table is unchanged. Refused on `complex`. `>T` and `<T` exclude the bound, a single `T` takes rows
  within one integration (the first row's EXPOSURE), `N~N` is accepted, `&` between scan clauses is an error.
  `rang.cal_select` is written clean-room from casacore note 263 and casadocs (section 7) and is MIT. Without the keys
  the configuration, its stage hash and the outputs are as before.
- Calibrate (#75, `research/cal-select.md`). **Behaviour change:** an Xf term with `solint: inf` and no `combine` now
  combines scans (`combine: scan`): one cross-hand phase spectrum over all the polarisation calibrator's scans,
  instead of one per scan, as CARACal (`combine='scan'`) and CASA's polcal default (`'obs,scan'`). Results change only
  for an Xf without `combine` on a polarisation calibrator with more than one scan, and the Df solved after it; every
  configuration on record already writes `combine: scan` for Xf, so their results and stage hashes are unchanged.
  `combine: ''` gives the earlier per-scan solve. KCROSS stays per scan by default (CASA's gaincal, CARACal);
  `combine: scan` is recommended for it when the polarisation calibrator's scans are hours apart (the calibrate
  how-to).
- Calibrate (#76): `rang-core config check` and configuration loading refuse a `calibrate.model.standard` that the run
  would refuse, listing the known standards; `standard: manual` points to `source: manual`. Manual models with Stokes I
  not above 0 Jy, `reffreq_hz` not above 0 or a non-finite value are refused at the check too. Given an MS, the check
  also refuses a primary field not in the setjy standard, a model not verified against CASA, and channels outside the
  model's valid range, which the run refused only when writing the model.
- Calibrate (#77): `calibrate.model.extrapolate: true` (setjy only) evaluates the standard's polynomial outside its
  valid frequency range, such as the CARACal 2016 PKS 0408-65 cubic (843 MHz–20 GHz) at UHF. The run warns and records
  the out-of-range span per field and window under `extrapolated` in the model receipt. The default, `false`, keeps the
  earlier refusal; without the key, or with `false`, the stage hash is unchanged.

#### Imaging

- GeMClean (`research/speed-research-2.md` 4c-4e). **Behaviour change:** with `-multiscale` (`image.multiscale: true`)
  the minor loop's convolutions run on f32 transforms and the twice-convolved PSFs are held in f32; images, model and
  major cycles stay f64. 1.55 times faster and 4.9 GiB less at 4800² with 6 channels; a selfcal of four images 6,195 s
  to 3,351 s. Not the bytes of 0.5.0: the image differs from the f64 one by 0.10σ off source and 0.99σ on source at a
  dynamic range of 12,000, as two f64 runs that differ in rounding do; at 170,000 (J1939−6342) 1.34 times as much
  off source and 1.50-1.55 times on source (frozen limit 1.5, taken as not met), so use the f64 path above a dynamic range of about 1e4.
  `-multiscale-double` (in a run: `image.extra_args: ["-multiscale-double"]`) gives the f64 path. Scale 0 reads the
  PSFs in place and the convolved maps are reused (same bytes, 1.10 times).
- **Behaviour change:** `gemclean -multiscale` runs the minor loop's resync as one Fourier product per channel
  (`research/p10-fourier-minor.md`): wall time −16 % at 6,144² (4 channels, limit 44 GiB),
  −11 % at limit 20, −19 % on S3 (4,096², 4 channels) and −24 % at 3,072² with 8 channels (glacier, exclusive, 16 threads, a 300 s cut;
  one or two valid runs per arm). Restored images within
  3e-4 σ of before but not byte-identical. The third cache takes 0.2 to 1.0 GiB more memory at 3,072², 0.8 at
  4,096² and 2.8 at 6,144² with a roomy limit (none at limit 20, where the caches shrink), and it counts in the estimate against
  `-memory-limit`, so a limit that just fits the previous path can be refused. `-no-multiscale-fourier-resync` (`image.multiscale_fourier_resync: false`) gives the
  previous images byte for byte. `-multiscale-shape gaussian` and a kernel wider than its scale's border keep the
  previous path and log a line; with an explicit `-multiscale-fourier-resync` they are refused.
- GeMClean's multiscale loop runs the per-channel convolutions of all channels at once
  (`research/conv-channel-parallel.md`): byte-identical, a 3-cycle S3 run takes 0.84 × the time.
- Multiscale `find_maxima` convolves and scans a group's active scales at once: byte-identical in 36 of 36 S3
  replay pairs; `find_maxima` 6.7 → 3.9-4.1 s (f32), 8.7 → 6.2 s (f64) on a cut. Without a memory limit each scale
  keeps an n × n f64 map for the run (184 MB at 4,800²).
- `gemclean -multiscale-trace`: per-scale timers and a per-loop trace in the report. The twice-convolved PSF cache
  takes the other caches' unused share (35 of 35 FITS byte-identical).
- `gemclean -fits-mask-scales` (opt-in; `research/mask-scales.md`): keeps every multiscale scale inside the FITS
  clean mask (eroded per scale). Measured null on ESO 137-006 (residual rms 1.23 ×); same bytes without it.
- GeMClean can start from an earlier run's model (`research/selfcal-warm-start.md`; research flags, off by default.
  In selfcal measured as a null and not wired into the pipeline: 0.67 times the stage time on ESO 137-006, but the
  deepest negative 5.9σ deeper against a limit of 1σ): `gemclean -start-model <prefix>` reads the model images of an earlier run on the same grid
  (`<prefix>-model.fits`, or `<prefix>-0000-model.fits` ... with `-channels-out`; another size, pixel scale or phase
  centre is refused), takes every residual against start + what the run adds and writes and predicts the sum;
  `-dirty.fits` then holds the residual of the start model. Stokes I, on the Högbom and multiscale paths, one or
  several channels, joined or not; refused with `-predict`, `-replay`, `-replay-dump`, `-stop-rule certified`,
  `-gram-operator`, `-floor-iterations` and `-audit`; start images of other frequencies than the run's output
  channels (1 kHz) are refused. `gemclean -save-masks` writes the automatic masks as they stand at the end to
  `<name>-masks.fits` (one plane per scale with `-multiscale`), and `-start-model` continues them when
  `<prefix>-masks.fits` exists (same grid and scale list, else refused; absent: a warning and empty masks), so the
  masked phase also covers the earlier image's components. Without the flags nothing changes (same bytes).
- GeMClean's worker pools get 64 MiB stacks (#57, `research/gemclean-57.md`): the deepest rayon worker reached
  1,867 KiB of the 2,048 KiB default at `-j 128`. Images byte-identical on 90 FITS.
- The wgridder's visibility order is 64-bit past 2^32 − 1 visibilities in one plan, where it was truncated (a wrong
  misfit sum, not a crash; #57, `research/gemclean-57.md`): 32-bit below, as before; 45 FITS byte-identical.
- Removed (research closed as null; off by default, so outputs without them are the same bytes): `gemclean
  -multiscale-bias-reference` and `-multiscale-point-cap` (issue #23 step 4, `research/multiscale-flux-fix.md`, null
  on 2026-11-16), and `-multiscale-lattice`, added and removed in this cycle (`research/coarse-scales.md`, N7 closed
  as null on 2026-12-07). `-no-negative` stays. The reports lose `lattice_rule`, `lattice_step`, `bias_reference` and
  `point_cap`, which only those flags wrote.

#### Memory

- **Behaviour change** (#71, `research/multiscale-memlimit.md`): GeMClean estimates its peak for `-multiscale` with
  several output channels and refuses a run above `-memory-limit` (`data.memory_limit_gb`, default 8) before the first
  PSF, naming the figure; such runs went unchecked. An image of 6,144² needs about 19.4 GiB
  with 4 channels and 31.1 with 8 (estimates on a 300 s cut; 18.8 and 32.2 with
  `-no-multiscale-fourier-resync`), so the limit must be raised.
  The same path's peak is lower, with byte-identical FITS for the same resync: 3,072², 4 channels, limit 8:
  9.36 to 7.0 GiB per loop, 10.06 to 7.25 with the Fourier resync.
- With `-memory-limit`, the multiscale loop counts its working images and runs fewer channels at once when they
  do not fit (`research/gemclean-memlimit.md` section 8): byte-identical; S3 at 12 GiB peaks at 12.01 GiB instead
  of 14.19. A binding limit lengthens the clean by 3-12.5 % (one run each).
- GeMClean with `-join-polarizations` (where `-reorder` is the default) keeps the gridder plans, sorted weights
  and uvw in its temporary file between residuals (#32, `research/iquv-mem.md`): peak memory 0.72 × on a
  2,048² IQUV × 8-channel cut (9.53 to 6.89 GiB), major cycles 1-2 % longer (wall time within run-to-run
  spread), FITS byte-identical.
  The temporary file grows by those arrays (about 1.7 GB on that cut).
- GeMClean memory, second pass (#32, `research/iquv-mem2.md`): beam exteriors and residuals are held as the `f32`
  values the single-precision gridder produced (every path with a beam; `-double` stays `f64`), and with
  `-reorder` the beams' spectra and each major cycle's residuals wait in temporary files and are read at an
  offset. Joined IQUV at 2,048² × 8 channels, peak resident memory on Linux: 7.28 to 3.25 GB on E2-N J1331+3030
  (2.31 × WSClean 3.7's, was 5.16 ×) and 7.20 to 3.53 GB on the small cut; wall time 1.05 × and 1.02 ×
  (side by side on a shared host); FITS byte-identical. The temporary files grow by 16 B × (n+1) × 2n per beam
  (2.15 GB at that size) and 4 B × n² per image and major cycle
  (`<name>-dirty-<n>.residual-<cycle>.tmp`, removed as the cycle ends).
- GeMClean memory, third pass (#32, `research/iquv-memory.md`): with `-reorder`, each beam's exterior waits in
  the temporary file while the later PSFs are gridded, and is read back before the clean. Joined IQUV at 2,048² × 8
  channels on the small cut (Windows): peak private memory 3.44 to 2.75 GiB, and the peak is now the minor cycle;
  FITS byte-identical. The temporary file grows by 4 B × (2n−1)² per beam (1.07 GB at that size).

#### MSv4 stores

- `rang.msv4_convert` (#5, `research/msv4-scope.md`; `[msv4]` extra, no new dependency): rang's own MSv2 → MSv4
  converter (`ms_to_store`, an xradio 4.0.1 processing set, with `MSV2_*` variables so the MS comes back exactly) and
  store → MSv2 (`store_to_ms`, through rang's table writer, for rang's, xradio's and xarray-ms's stores), both as
  chunk tasks. Works on Windows, where xradio's converter (arcae) does not install. On the fixture, a 12,480-row cut
  and seven edge cases the round trip is bit-identical, and rang's stores equal xradio 1.3.1's cell for cell and
  pass its schema check.

#### Light curves and time series

- `rang-core lightcurve --stokes V` (#62, `research/ts-v-62.md`): light curves, snapshots and dynamic spectra of
  Stokes V, WSClean's `-pol V` for linear feeds (V = -i (XY - YX)/2, weight min(4 w_XY, 4 w_YX)). The default `I`
  is unchanged.
- `rang.filterbank` (#19, `research/bf-timeseries-scope.md`): reads SIGPROC 8/16/32-bit filterbank files, equal to
  sigpyproc 2.0.0 on five generated files. No writer, no search yet.

#### Clusters and shared hosts

- `data.executor: dask` (#4, `research/multinode-4.md`): flag, the `complex` solve and `complex` apply hand their
  chunk tasks to Dask workers through `distributed` (optional: `rang-core[dask]`; `rang-core[dask-hpc]` adds
  dask-jobqueue): a LocalCluster of `data.processes` workers, a running scheduler (`data.dask_address`), or one Slurm or
  PBS job per worker (`data.dask_cluster: slurm | pbs`, `rang-core dask script` prints the job script). One Dask thread
  x N rayon threads per worker; results bit-identical to one process. SLURMCluster tested on CI's one-node Slurm and a
  two-node Slurm in containers; PBS and real sites not tested.
- Seven extension bindings now release the GIL while their kernel runs (`cal_parang_rotate`, `cal_kcross_solve`,
  `cal_xf_solve`, `cal_df_solve`, `cal_fluxscale_scale`, `cal_gain_apply_refant`, `cal_bandpass_fill_gaps`); results
  unchanged.
- `tools/apptainer/rang-core.def`: an Apptainer image of rang-core from its wheels, with distributed and dask-jobqueue.
- `tools/heavy_lock.py` on Windows measures jobs started below Git Bash, which read 0 cores and lent their
  slots: a named outer Job Object holds every hold's processes and `status` reads it. A missing reading or an
  older copy's Windows measurement does not lend; on Linux, orphans left in the job's process groups count
  (`research/lock-msys.md`).
- On Windows a reader of a run's `state.json` no longer races the writer (16 of 360 writer give-ups under file
  churn before, 0 of 450 after).

#### Pipelines, agents and tools

- Stimela Ninja recipe (#70, `research/ninja-recipe.md`, `docs/howto/stimela.md`): `recipes/rang_ninja.py`
  runs flag, calibrate, apply and image as binary cabs on `rang-core` (extra `stimela-ninja`, Python 3.11+, not on
  Windows). On A1 small every MS column, table and FITS pixel is bit-identical to the four commands by hand; a
  rerun skips every stage.
- `rang-core mcp` (#27, `research/mcp-server.md` section 7): a read tool `gemclean_options` (the options the
  `gemclean` tool accepts, and gemclean's usage). **Behaviour change:** `--root` now also bounds the MS a run
  directory's `state.json` names and the log a job file names; the `gemclean` tool refuses an image prefix inside a
  Measurement Set and a `-model-column` whose name does not start with `MODEL`.
- `tools/agent_bench.py` (#27, `research/agent-benchmark.md`): an agent benchmark of seven small tasks scored at
  frozen-gate bounds, with a runner for an MCP-capable agent and a scorer that needs none. No agent result is reported.
- `tools/dev_bench.py` gains `dev-smoke-sky` (dev-smoke's MS with the static mask on every baseline and F in the
  target chain): 12 sources over 240 σ, for comparing images (`research/dev-smoke-source.md`).
- `tools/provenance_check.py`: re-reads a research note's numbers from its linked archives; a report with
  unvalidated flags, not part of `check_all` (`research/provenance-check.md`).
- `tools/oracles/presto/Dockerfile` builds PRESTO 6.4.0 as the future time-series oracle (#69).
- `tools/oracles/obit/` builds Obit MFImage as a second imaging oracle (#73, `research/v5-obit.md`; GPL-2.0+,
  oracle only, no Obit code in the repository).
- `tools/dev_bench.py` hashes gemclean's `memory_estimate` without the figures made from the measured resident memory
  (`bytes`, `gib`, the phases' `bytes`, `resident`, `resident_peak`, `cache_hold`, `channels_at_once`), so two
  identical runs no longer differ there.

## 0.5.0 (2026-12-02)

0.5.0 brings a faster pipeline, calibration and imaging on MSv4 stores, the testers' list
(#57-#60, #48) and self-calibration within 8 GB. It also runs MeerKAT UHF end to end, and
**UHF is not yet validated** ([#11](https://github.com/gijzelaerr/rang-core/issues/11)):
`rang-core run` takes two public UHF tracks (D 1752418159; H 1726220298, resumed once) through every
stage, but the gate frozen in `research/uhf-gate.md` before any UHF visibility was read is not met:
rows on both tracks miss their tolerances. Every row read so far is listed under Known limitations,
met or missed. The rows of H still open are finished after the release and reported on #11.

### Highlights

- **Faster runs**: the whole pipeline 5.2 × faster than 0.4.0 on dev-smoke, a 256-channel cut of
  UHF D (1,281 / 1,294 s against 261 / 235 s; calibrate 16.9 ×, image −28 %, selfcal −61 %; glacier,
  exclusive, 16 threads, Df left out of both arms because 0.4.0 fails it). Flags, tables and
  CORRECTED_DATA are byte-identical to 0.4.0's, the image within P2's tolerance; the self-calibrated
  image is not (below, Known limitations). Full-size timings come with the next release. Byte-identical
  to the slower path unless a tolerance is named:
  - the sky-model predict by phase recurrence across channels: 4.5 × per term on one thread,
    9.4 × at 8 threads on D's rows, within 1e-9 of the direct loop (measured 9.2e-15);
  - GeMClean's multiscale shapes convolved on the smallest sufficient FFT grid (P2): on a 6,144² cut
    of D minor loop + resync −32 %, wall −25 %, within its frozen tolerance (restored image 7.5e-9 Jy
    against a 9.7e-5 Jy noise σ, model flux 6e-11, same components);
  - time averaging for the gain solves in Rust, antenna-parallel solve sums and a disk cache of the
    first replay pass: on dev-smoke calibrate −15 %, the self-calibration solve −68 %;
  - the component model step in parallel: 6.6 × at 16 threads; UHF D's model step 2.8 h on nash,
    against about 77 h projected before;
  - self-calibration reads its input column once and drops the copy pass: stage −4.0 % with one
    chunk, −16.2 % with four (E2 pilot, exclusive, 8 threads; [#49](https://github.com/gijzelaerr/rang-core/issues/49),
    [#50](https://github.com/gijzelaerr/rang-core/issues/50));
  - self-calibration round 1 reuses the `image` stage's files when they are provably the same image:
    one GeMClean run less, 28,587 s on D, so D's run would take about 154 ks instead of 182.5 ks
    (projected from D's own products, not rerun);
  - GeMClean's multiscale cache sized to memory: minor loop −45 %, wall −22 % on a 4,096² cut
    (one run per arm, shared hold; not measured at D's 6,144²);
  - chunk tasks over processes ([#3](https://github.com/gijzelaerr/rang-core/issues/3)): calibrate
    1.65 × and apply 1.38 × at 8 processes; peak RSS 17.0 → 1.8 GB.
- **MSv4 stores ([#5](https://github.com/gijzelaerr/rang-core/issues/5))**, written by xradio 1.3.1 or
  xarray-ms 0.5.14, without conversion:
  - `flag`: bit-identical to the converted MS on 9 cases, with flag versions;
  - `calibrate` (complex terms, unity or column model): 130 of 130 deciding solutions bit-identical
    to the MSv2 stage on 10 cases;
  - `apply`: CORRECTED_DATA and FLAG bit-identical on 10 of 10 cases for both writers;
  - `image`: within 1.6e-6 of the peak of the MSv2 image, 36 of 36 arms.
- **MeerKAT UHF runs end to end, not validated ([#11](https://github.com/gijzelaerr/rang-core/issues/11))**: band detection (UHF
  544-1088 MHz, L, S), PKS 0408−65 as CARACal models it (setjy standard `caracal`), and a frozen
  gate against CASA 6.7.6, Tricolour 0.2.1, WSClean 3.7, QuartiCal 0.2.7 and CARACal. Block D:
  `rang-core run` rc 0 in 182,501 s on nash (flag 4,890, calibrate 38,991, apply 2,991, image
  28,105, selfcal 107,331 s; peak 67 GB). On both blocks rang's flags after its flag
  stage equal Tricolour's cell for cell; K, Xf and the two calibrator composites differ from CASA's by more than the frozen
  tolerances. All values are under Known limitations.
- **Self-calibration in 8 GB ([#34](https://github.com/gijzelaerr/rang-core/issues/34))**: the default
  `selfcal` on the E2 pilot peaks at 7.53 GiB instead of 9.30. GeMClean checks its own peak
  estimate (1.03-1.08 × the measured peak on 9 cases) against `data.memory_limit_gb` before the PSF
  pass and stops with the figure to raise it to.
- **Light curves ([#9](https://github.com/gijzelaerr/rang-core/issues/9))**: `rang-core lightcurve`
  agrees with WSClean 3.7 `-intervals-out` and an exact DFT on held-out data, read once: 1.5e-7 of
  the peak, within 3.1e-6 σ, 7 of 7 injected pulses. Dynamic spectra with `--channels-out`.
- **Cluster runs ([#4](https://github.com/gijzelaerr/rang-core/issues/4))**: `rang-core spool submit`
  on Slurm and PBS; flag, calibrate and apply bit-identical to one process, killed workers recovered.
- **Direction-dependent calibration ([#15](https://github.com/gijzelaerr/rang-core/issues/15)), in the
  library only**: QuartiCal's DD solve ported (parity 7e-16), facet imaging matched to WSClean 3.7
  (7.3e-8), and on the real ESO 137-006 field rang's facet DD path reads at oracle level against
  QuartiCal 0.2.7 + WSClean 3.7 (ρ 0.994 and 0.997); DD lowers the held-out residual to 0.69 × DI's.
  No pipeline stage calls it yet.
- **The testers' list** (Killick for Oleg Smirnov), worst first:
  - #57, GeMClean segfault: not reproduced; `RANG_GEMCLEAN_TRACE` names the stage of a crash;
  - #58, flags at the gain solve: `calibrate.solver_flags`, cell for cell QuartiCal's `mad_flags`,
    outcome null, off by default;
  - #48, empirical weights: `apply.reweight` with the `clipped` statistic, off by default (5 % worse
    at Briggs −0.5 on E2-N's target);
  - #59, known RFI: `flag.known_rfi: meerkat_l`, off by default;
  - #60, K with the reference antenna's baselines flagged: met by 0.4.0's `refantmode: flex`.
- **A Galactic Centre tutorial** (`docs/tutorials/galactic-centre.md`): RCW 41 from public MMGPS-L
  data, 14 pointings, 8:40:56 on nash, robust σ 42 µJy/beam.

### Behaviour changes

- GeMClean refuses a run whose peak estimate is above `data.memory_limit_gb` (default 8), naming the
  figure. Campaigns that image lightly flagged data at the default must raise it.
- `rang-core lightcurve` uses unit weights by default; `--weights ms` gives the old output byte for
  byte.
- On an xradio store, the base data group with CORRECTED_DATA reads the store's weights W, not
  1/σ².
- `gemclean -j`, `image.threads` and `data.threads` left unset follow `RAYON_NUM_THREADS` (all cores
  when it is unset).
- GeMClean's multiscale cache takes `-multiscale-cache-gb`, else the headroom under `-memory-limit`,
  else half the available memory (never below the old 2 + 2 GB). Images are unchanged.
- `-report.json` drops `memory_estimate.phase`.
- `apply.reweight` (off by default): `clipped` is the default statistic, and `smooth` fills only short
  blocks.
- Model visibilities from a component list (calibrate's model step, casa-model) change at rounding
  level (within 1e-9; the phase recurrence above). `RANG_PREDICT_METHOD=direct` gives 0.4.0's values.
- GeMClean multiscale images change at rounding level (P2, above); a component pick can flip, so a
  clean run into the noise can end elsewhere (Known limitations).
- Df under `calibrate.average_time` now detects an unpolarised calibrator's gauge when the XX and YY
  weights differ (one shared weight in the gauge test). Before, the gauge stayed free: on UHF D Df's
  median SNR was 11.5 with `gauge_fixed` false; on dev-smoke every Df solution was flagged and
  calibrate stopped. Tables of the other terms are byte-identical (`research/df-gauge.md`).

### Measured, nothing shipped

- F7 flagger: F for both classes ([#64](https://github.com/gijzelaerr/rang-core/issues/64), [#1](https://github.com/gijzelaerr/rang-core/issues/1)).
  Targets passed validation and failed three gates on the one held-out read (G-drop 0.060 against
  0.05, R5 0.758 against 0.80, R3 17.1). F8 is drafted for v0.6.0.
- Flags at the gain solve ([#58](https://github.com/gijzelaerr/rang-core/issues/58)): null twice. On E2-N they lowered J1744−5144's flux
  by 1.0 % (0.5 % with the preset as the only raw flagging).
- Gate 3c on native data ([#7](https://github.com/gijzelaerr/rang-core/issues/7)): explained, not met. Averaging n channels scales each
  visibility by sin(nπx)/(n sin πx); at n = 2 the dirty-peak loss at E2-N's half-width is 8.1 %
  (natural). GeMClean now reports the predicted loss and warns above 1 %.
- DD: a multi-scale minor cycle in the DD loop hurts (DD12); facets below half power hold no
  calibrated flux under any rule tried (DD14, DD15).
- DL4s stage 3 screening ([#44](https://github.com/gijzelaerr/rang-core/issues/44)): outcome pilot by the
  frozen count (9 unflagged outlier pairs), thin class by class; the pilot is on v0.8.0. The −2,392 ns delay on block 1678312253 is in the data (m054 alternates sign
  channel to channel from scan 50), not a solver defect; K now warns on such delays.

### Known limitations

- **UHF not yet validated ([#11](https://github.com/gijzelaerr/rang-core/issues/11))**. Rows read so
  far, against `research/uhf-gate.md` section 5. The gate is not met: it needs every gated row on H
  met (section 9), and four of H's 3b rows miss.
  - D, met: 1 (every stage); 2a (flags equal after each restore); 2b readers (casacore, casa-ro,
    WSClean, dask-ms exit 0); 2c; 3a (0 of 5,887,623,168 cells differ); 3b KCROSS (max 0.0185 ns
    against 0.02); 3b Df (median 2.1e-4, p95 7.4e-4); 3b Gpol (median 0.077 deg); 3c compact (n 66,
    median 0.9999, scatter 0.71 %); 3C 286 parity (max |dchi| 0.05 deg); target compact (n 68,
    median 1.0006, scatter 0.75 %); target noise and dynamic range (rms 0.998x, peak/rms 1.002x);
    self-calibration rms (0.953 against 1.02); self-calibration gains against QuartiCal (class B);
    model row (3.3e-8 of the peak against 1e-5).
  - D, missed: 2b applycal against rang (1.16e9 of 4.0e9 cells over class C, max 29.5 eps); 3b K
    (median 0.013 ns, p95 0.042 ns against 0.01 and 0.03); 3b Xf (p95 10.7 deg against 2); the
    fcal and gcal composites (medians 6.2e-3 and 2.9e-3, p95 0.057 and 0.056, against 7e-4 and
    3e-3); 3c dirty L-inf (1.3e-3 of the peak against 1e-6); secondary |dchi| (28.7 deg against 1;
    the source is unpolarised). The 3b misses are diagnosed in `research/uhf-3b-diag.md`: estimator
    definition and gap-filled channels, no code fix; no amendment was taken.
  - H, met: 2b readers (casacore, casa-ro, WSClean, dask-ms); 2c; 3a (0 of 8,533,155,840 cells
    differ); 3b KCROSS (max 0.0128 ns against 0.02); 3b Df (median 2.3e-4, p95 7.7e-4); 3b Gpol
    (median 0.059 deg); model row (3.3e-8 of the peak against 1e-5).
  - H, missed: 3b K (median 0.0119 ns, p95 0.0426 ns against 0.01 and 0.03); 3b Xf (median 0.695 deg,
    p95 5.33 deg against 0.5 and 2); the fcal and gcal composites (medians 5.1e-3 and 6.3e-3, p95
    0.093 and 0.092, against 7e-4 and 3e-3). Gate 1 as scored: every stage is done, but the run was
    resumed once, after a full disk quota stopped `apply`, and left two receipts where the frozen
    reader wants one. The diagnosis of D's misses has not been repeated on H.

  Still open on H: 2a on the run's own MS, 2b applycal, 3c, the secondary, 3C 286 parity,
  J0408-6545 leakage and flux transfer, the target rows and the self-calibration rows; gate 4 is
  reported only. They are finished after this release and reported on #11, and cannot change the
  outcome.
- **MSv4 stores**: `calibrate` takes complex terms only, with a unity or column model (no K, B, F,
  polarisation terms or setjy on a store); `selfcal`, `write_model` and GeMClean's memory limit
  are refused or unchecked on a store; chunk tasks re-read the store (402 s against 25 s at
  `chunk_rows` 7).
- **Native data, gate 3c ([#7](https://github.com/gijzelaerr/rang-core/issues/7))**: E2-A and E2-N do not meet it with rang's channel
  averaging (dirty L∞ 4.97e-3 and 5.46e-2; 9.19e-6 and 1.13e-6 without). E2-N's unaveraged compact scatter, 1.31 %, is not reproduced in simulation
  and stays unattributed. E2-N outside tolerance after the corrected CASA chain: J1744−5144 χ 4.88°
  (limit 1°), target compact scatter 2.40 % (limit 1.5 %).
- **Direction-dependent calibration** is library code, not a stage. Facet flux against RACS is not
  claimed: apertures −38 % to +22 % on ESO 137-006 ([#66](https://github.com/gijzelaerr/rang-core/issues/66)).
- **S band** is not validated; its gate is frozen (`research/sband-gate.md`).
- **#57** (GeMClean exit −11 on a 10.6 h track) is not reproduced.
- **No learned stage ships weights**; DL6's agent test still waits for a stage that passes ([#46](https://github.com/gijzelaerr/rang-core/issues/46)).
- **GeMClean's memory check** covers the single-image path of one polarisation only; other paths log
  that they are not checked.
- **Speed figures** above are from cuts and single runs; full-size timings come with the next
  release (the UHF gate's D and H runs used builds without this release's later speed-ups).
- **Self-calibrated image on dev-smoke differs from 0.4.0's by 7.1 σ** (model flux −7.2 %,
  components −1.9 %). The input gains differ by 7.8e-7 (the predict's rounding), and a final clean
  run to q_final/q0 0.978 with about 290,000 components amplifies it. Not judged better or worse
  (`research/run-speed.md` 8.3).
- **On 16 × channel-averaged UHF data the CARACal flag strategy leaves GSM-900 RFI** (931-959 MHz)
  on baselines over 700 m, where its static mask stops. On dev-smoke, a 256-channel cut of D, that
  stops Gsec converging on one secondary scan, and F with interpolation then flags 98.5 % of the
  target; with the mask on every baseline Gsec converges and the target is 22.1 % flagged. D at full
  resolution is not affected: Gsec converged on all four secondary scans and F flagged no antenna
  (`research/gsec-scan3.md`).
- 0.4.0's limitations still hold (below), apart from those listed as fixed here.

### Issues

From `gh issue list -R gijzelaerr/rang-core` on 2026-11-30: issues closed since 0.4.0, and the open
issues on the v0.5.0 milestone. Open issues are moved at the tag, as each outcome says.

| # | Title | Outcome | Note |
| --- | --- | --- | --- |
| 3 | Chunk task API, multi-process on one node | done: identity exact; calibrate 1.65 ×, apply 1.38 × at 8 processes; criterion 6 (wording) not passed as frozen | [chunk-task-api-1b.md](https://github.com/gijzelaerr/rang-core/blob/main/research/chunk-task-api-1b.md) |
| 7 | Native MeerKAT data (E2-N) | progressed: CASA chain rerun, 3b within tolerance; gate 3c explained, not met; to v0.6.0 | [gate3c-averaging.md](https://github.com/gijzelaerr/rang-core/blob/main/research/gate3c-averaging.md) |
| 9 | Light curves from residual snapshots | closed 2026-11-29: met under protocol 3 | [ts-p1.md](https://github.com/gijzelaerr/rang-core/blob/main/research/ts-p1.md) |
| 11 | UHF band | not yet validated: gate not met, rows read on D and H in Known limitations; the rest of H after the release, reported here | [uhf-gate.md](https://github.com/gijzelaerr/rang-core/blob/main/research/uhf-gate.md) |
| 34 | Self-cal memory | closed 2026-11-28: default selfcal 7.53 GiB; GeMClean memory limit | [gemclean-memlimit.md](https://github.com/gijzelaerr/rang-core/blob/main/research/gemclean-memlimit.md) |
| 48 | Native L0 weights | `clipped` statistic shipped, off by default (5 % worse at Briggs −0.5 on the target) | [weights-48.md](https://github.com/gijzelaerr/rang-core/blob/main/research/weights-48.md) |
| 50 | One averaged read for Sp and Sa | closed 2026-11-28: selfcal reads its input once | [selfcal-io.md](https://github.com/gijzelaerr/rang-core/blob/main/research/selfcal-io.md) |
| 58 | Flagging inside the solver | closed 2026-11-26: shipped off by default, outcome null | [solver-flags.md](https://github.com/gijzelaerr/rang-core/blob/main/research/solver-flags.md) |
| 60 | K fallback without a baseline to the refant | closed 2026-11-26: met by `refantmode: flex` | [k-fallback-60.md](https://github.com/gijzelaerr/rang-core/blob/main/research/k-fallback-60.md) |

Also closed since the 0.4.0 tag, shipped in 0.4.0: #40, #42 (F), #51, #55, #56. Progressed on other
milestones: #4 (Slurm and PBS), #5 (MSv4 stages), #15 (DD16 at oracle level), #57 (trace), #59
(preset shipped, off by default), #67 (thread caps in the heavy lock).

### Changes since 0.4.0

#### MeerKAT bands

- MeerKAT band detection (#11, `research/uhf-11.md`): `rang.meerkat.BANDS_HZ` names UHF (544-1088 MHz),
  L (856-1712) and S (1750-3500); a stage given channels outside L warns once, naming the band. On
  CARACal's `firstpass_UHF.yaml` the Tricolour port equals Tricolour 0.2.1 flag for flag (0 of
  1.18e9 cells differ, P1).
- PKS 0408−65 has a flux model: setjy standard `caracal` (CARACal's 2016 cubic from
  `southern_calibrators.txt`, valid 843 MHz-20 GHz, evaluated exactly; below 843 MHz only with
  `extrapolate=True`), aliases `J0408-6545`, `PKS0408-65` and `0408-658`, and `rang.fluxstd.CARACAL_0408`,
  the `setjy(standard='manual')` fit CARACal gives CASA (#11).
- `calibrate.polcal.model.source: pb2013`: Perley and Butler (2013) for 3C 286 at 1.45-3.75 GHz
  (`rang.calmodels.PB2013_XCAL`), for S band; other sources are refused (#18, `research/sband-gate.md`).
- The UHF gate (#11, `research/uhf-gate.md`) and the S-band gate (#18, `research/sband-gate.md`) are
  frozen before any read of their data; UHF blocks D 1752418159 and H 1726220298, S-band S0
  1747682474 and S1 1680455600.

#### MSv4 stores

- `rang-core calibrate` and `apply` (and `run` with those stages) take an MSv4 store (#5,
  `research/msv4-calibrate.md`, `research/msv4-apply.md`). Calibrate takes `complex` terms with a
  `unity` or `column` model, in the store's row order; K, G, B, A, F, the polarisation terms, setjy,
  `manual` and `lsm` models are refused by name. On 10 cases with xradio 1.3.1 deciding and xarray-ms
  0.5.14 reported, all 130 deciding solutions are bit-identical to the MSv2 stage (flags, iterations),
  also at `processes` 2 and `chunk_rows` 7. Apply writes CORRECTED_DATA and FLAG into the store's
  `corrected` group per chunk, with flag versions; bit-identical to the MSv2 stage on 10 of 10 cases
  for both writers.
- MSv4 weights (#5 M5, `research/msv4-weights.md`): a store's weights are bit-identical to the MSv2
  WEIGHT_SPECTRUM for every data group on 13 cases; σ comes from SIGMA_SPECTRUM on xarray-ms stores
  and is refused on xradio stores, which keep none. **Behaviour change:** xradio's base group with
  CORRECTED_DATA now reads W, not 1/σ².
- `rang-core image` and `run` take an MSv4 store (#5, `research/msv4-image.md`): GeMClean reads the store's
  base or `corrected` group through `rang.msv4.ImageSource` and the extension, in the store's row order, with
  the MSv2 path's Stokes and weight code; the store is not written (`write_model`, `-predict`, a gemclean
  binary by path and selfcal are refused on a store).
- `rang-core flag CONFIG STORE` (and `rang-core run` with `run.stages: [flag]`) on an MSv4
  processing set: the flag stage through `rang.msv4.flag` with the MSv2 command's run directory,
  flag versions (`<store>.flagversions/`, byte copies of each partition's flag variable;
  `rang.msv4_flags.restore_flags`) and write-back journal. Other stages refused a store at that merge; calibrate, apply and image now take one
  (above) (#5, `research/msv4-cli.md`).
- On an xradio 1.3.1 store `flag.fields` takes the MSv2 field name (`J1939-6342`), the stored
  `<name>_<FIELD_ID>` (`J1939-6342_0`) staying an alias, and the flag summary's groups report the
  MSv2 `field`, `field_id` and `store_field`, so the run directory equals the MSv2 run's on both
  writers; the flags written are unchanged (#5, `research/msv4-cli.md` amendment A3).

#### Calibration and self-calibration

- Calibrate and apply run as chunk tasks over `data.processes` (#3, `research/chunk-task-api-1b.md`):
  every term (K, G, B, F, Gpol, KCROSS, Xf, Df) and apply bit-identical to one process; at 8
  processes calibrate 1.65 × (681 to 417 s) and apply 1.38 × faster; peak RSS 17.0 → 1.8 GB (nash,
  exclusive, one repeat).
- Self-calibration I/O (#49, #50, `research/selfcal-io.md`): the input column is read once per stage
  (twice or four times before), round 2 reads none of it, and the separate copy pass is gone (its write
  runs inside round 1's apply). Bit-identical on the E2 pilot at one and four chunks (gain stores,
  CORRECTED_DATA, CORRECTED_1GC, MODEL_DATA, FLAG, all 15 FITS). Stage 609.5 → 585.0 s with one chunk
  (−4.0 %), 702.3 → 588.4 s with four (−16.2 %); glacier, exclusive, 8 threads.
- The copy now inside round 1's apply makes that step look 2.6 × slower than 0.4.0's on dev-smoke
  (4.6 → 12.0 s); 0.4.0 copied in an untimed pass, and copy plus apply is 9 % faster
  (`research/run-speed.md` 8.4).
- Self-calibration round 1 takes the `image` stage's files when they are provably the same image
  (same GeMClean binary and argv up to `-name` and `-data-column`, same column, no mask or written
  model, every file's SHA-256 as recorded); the round's record gains `reused_from` and
  `reused_column`. On UHF D the two hold the same 45 FITS: one GeMClean run less, 28,587 s
  (`research/run-speed.md` 6.1).
- `core.predict_components` (calibrate's and casa-model's component model step) runs in parallel over blocks
  of rows on rayon's pool (`RAYON_NUM_THREADS`, or the new `threads=` argument), bit for bit the
  single-threaded result at any thread count (`research/predict-par.md`).
- The component predict runs by phase recurrence across channels (exact cos/sin every 64 channels):
  4.5 × per term on one thread, 9.4 × at 8 threads on 2,000 of D's rows, within 1e-9 of the direct
  loop (measured 9.2e-15). `RANG_PREDICT_METHOD=direct` keeps the old loop
  (`research/speed-research.md`).
- Time averaging for the gain solves (`calibrate.average_time`, selfcal) sums in the Rust core;
  the solve sums run over antennas in parallel for intervals of at least 65,536 cells; a replay in more
  than one chunk keeps its first pass's arrays in `.npy` files beside the MS (removed after the solve).
  All byte-identical on dev-smoke: calibrate −15 %, the self-calibration solve −68 %, the bench −10 %
  (glacier, 6 slots; `research/run-speed.md` 6.5).
- Df's unpolarised-gauge test under `average_time` uses one weight for XX and YY
  (`research/df-gauge.md`; Behaviour changes).
- `calibrate.k_zero_start` (off by default): a K solved in chunks is now bit for bit the one-call K
  with the key on. The chunked replay traced the FFT start's stop only and gave the zero start the
  same iteration count, so delays differed by ~3e-6 ns and near-tie intervals could switch runs; both
  runs' stops are now replayed, in workers too. Key off unchanged (`research/k-ambiguity.md` 10).
- K with antennas cut off from the reference antenna (#60): no change needed. #53's `refantmode: flex`
  (the default since 0.4.0) was verified through `rang-core run` and on E2-N's real flags that cut 19
  antennas off m022: no K solution flagged, delays within 4.6e-4 ns (median) of CASA K at a refant that
  reaches them, target flags unchanged; `strict` reproduces the 0.3.0 failure (19 antennas, 31 % of G,
  Gsec and F) (`research/k-fallback-60.md`).
- `apply.reweight` (off by default): a new statistic, `clipped`, an iteratively 3σ-clipped variance
  with the exact truncation factor, now the stage's default (was `mad`). On simulations with known
  noise it is as efficient as statwt's `classic` (e within 0.0017 of the block-ideal floor, `mad`
  0.0045) and keeps its median ratio at 1.003 with 1 % of 100× outliers (`classic` 0.011, `mad`
  0.96). Blocks short of `minsamp` are now filled from the same baseline pooled over the field's
  scans, then from the scan's median over baselines (`fill: true`; `false` gives statwt's weight 0),
  so short calibrator scans no longer get weight 0. **Behaviour change for a non-off mode:** `smooth`
  now fills only the short blocks, as documented; it used to replace every block by the running
  median, which flattened the channel shape of the weights. The stage now warns when unflagged cells
  are left at weight 0. Measured on E2-N held out: thermal noise of natural weighting 1.7-3.6 %
  lower than with the raw L0 weights, but 5 % worse at Briggs −0.5 on the target, because the scan
  variance takes up slowly varying V on baselines under 150 m; the stage stays off by default
  (#48, `research/weights-48.md`).
- K solves warn (`rang.cal_delay.HalfPeriodDelay`) when a solution is within a quarter period of
  ±1/(2Δν), the delay of data that alternate in sign channel to channel, naming the antenna,
  interval, scan and value, and record it as `half_period_delays` in the K solution record of the
  calibrate summary. K tables are unchanged (`research/k-ambiguity.md`).
- `calibrate.k_zero_start`: each K solution record in the calibrate summary now carries
  `zero_start_intervals` (the intervals taken from the zero start), and a field solved in chunks
  reports every chunk's intervals in the field's numbering, not the first chunk's only. K tables are
  unchanged (`research/k-ambiguity.md`).

#### Flagging

- `calibrate.solver_flags.terms` takes a type (`G`, `B`) or the name of a G or B term: `terms: [B,
  Gsec]` flags the bandpass and the secondary's G and leaves the primary's G alone. With the preset as
  the only raw flagging the calibrators' noise is 3-9 × lower than the preset alone, but 4-7 % above
  CARACal's harsh strategy, and J1744−5144's flux 0.5 % lower: null (#58, `research/solver-flags-2.md`).
- `calibrate.solver_flags` (off by default; #58, `research/solver-flags.md`): residual flags at the gain
  solve. After each G or B solve, the residual `d - g_p m g_q^*` of the unaveraged cells is flagged per
  solution interval by QuartiCal 0.2.7's `mad_flags` rule (`mode: quartical`) or the antenna-factorised
  rule of `flag.residual` (`mode: rang`), with a per-baseline guard (`guard`, 0.8) and a minimum sample
  (`min_cells`). The flags are written to FLAG and the term is solved again (`rounds`, 2), with a
  relative tripwire on the solutions. `data.processes` 1 only. Experimental: it matches QuartiCal's
  `mad_flags` cell for cell, but the measured outcome is null (on E2-N it lowered J1744-5144's flux by
  1.0 % and kept less data than the harsh raw strategy; the note's outcome 4).
- `flag.known_rfi: meerkat_l` (default `none`; #59): MeerKAT L-band known RFI before the strategy.
  Three ranges are flagged on all baselines (850-900, 1658-1800 and 1419.8-1421.3 MHz), and 15
  satellite and transmitter bands on baselines shorter than 600 m. The lists are oxkat's, from SARAO's
  MeerKAT Cookbook (`rang.meerkat.KNOWN_RFI_L_ALL`, `KNOWN_RFI_L_SHORT`). Channels are selected as CASA
  `flagdata` selects `spw`. Non-MeerKAT or non-L-band data are refused. On E2-N it adds 6.1 % of cells
  (`research/solver-flags.md`).
- A cut of CARACal's calibrator first pass to its first three steps
  (`research/results/solver-flags/mk_rfi_flagging_mild.yaml`, not package data). It was meant as the
  mild raw strategy of #58's measurement. It is not mild: on A1 it flags 53 % of cells, against 29 %
  for the full strategy.

#### Imaging

- GeMClean reports the flux loss its channel averaging predicts (#7, `research/gate3c-averaging.md`):
  n channels averaged at their mean frequency scale a visibility by sin(nπx)/(n sin πx). `-report.json`
  gives the predicted peak loss at the image half-width, with a warning above 1 %; opt-in
  `-average-channels-max-loss <f>` (`image.average_channels_max_loss`, default null) takes the largest
  factor within f. GeMClean's predictor matches its dirty images within 6e-4. Byte-identical when
  unset. On E2-N at n = 2 the dirty-peak loss at the 1.707° half-width is 8.1 % (natural), 11.7 %
  (Briggs 0.5).
- GeMClean's multiscale cache is sized to memory: `-multiscale-cache-gb`, else the memory
  `-memory-limit` leaves above the resident set, else half the available memory (Linux `MemAvailable`,
  Windows `GlobalMemoryStatusEx`), never under the old 2 + 2 GB. A rebuilt convolver has the same bits,
  so only the rebuild count changes: on a 4,096² cut (S3, 4 channels joined, multiscale, `-j 6`) all
  25 FITS are byte-identical, convolvers built 172 → 7, minor loop 127.7 → 69.7 s (−45 %), wall 284.1
  → 222.0 s (−22 %); Windows, shared 6-slot hold, one run per arm (`research/run-speed.md` 6.2).
  `cache_bytes` in the report is a measured key.
- Multiscale shapes are convolved on the smallest 2-3-5-7 grid from `n + side/2 + 1` up to `2n`
  instead of `2n` (P2). Within its frozen tolerance on S3 (4,096²) and a 6,144² cut of D: restored
  image within 7.5e-9 Jy, model flux within 6e-11, components and major cycles equal; minor loop
  + resync −22 % and −32 %, wall −20 % and −25 % (`research/run-speed.md` 7).
- `gemclean -replay-dump <dir>` also writes each channel's dirty image and 2n PSF (f64), and
  `-replay` cleans from such a directory without visibilities, for A/B tests of the minor loop (additive;
  `research/speed-research.md`).
- `gemclean -j`, `image.threads` and `data.threads` left unset follow `RAYON_NUM_THREADS`, else all
  cores (#67, `research/lock-threads.md`).
- GeMClean's report is deterministic outside its measured keys (timings, `peak_memory_bytes`, the measured
  `memory_estimate` figures, the per-phase heap, resident and swap figures of `memory`): `memory_estimate.phase` is removed from `-report.json` (an argmax over measured
  resident memory that changed between identical runs; it drives no decision and stays in the log line and the
  refusal message), and multiscale CLEAN's reported `dq_predicted`, `gap` and `gap_relative` are summed in a
  fixed order (rayon's `sum` followed its work split). Images are unchanged.
- **`RANG_GEMCLEAN_TRACE`** (new, output only): one unbuffered stderr line as each gemclean and
  w-gridder stage starts (read, weights, each channel's 2n PSF, each grid, degrid and layout pass with
  its grid, support, planes and visibility count, each residual), with seconds, threads and resident
  set, so the last line before a crash names the stage. For #57 (an intermittent SIGSEGV, not yet
  reproduced; `research/gemclean-57.md`). Images are unchanged.

#### Memory

- GeMClean has `-memory-limit <GiB>` (#34): on the single-image path of one polarisation it estimates its
  own peak resident memory after the read and stops before the PSF pass, naming the figure, when the
  estimate is above the limit; other paths log that they are not checked. `image` and `selfcal` pass
  `data.memory_limit_gb` (default 8). Images are unchanged when the limit is not binding.
  **Behaviour change:** a run whose estimate is above the limit, default included, now fails with the
  figure to raise `data.memory_limit_gb` to (`research/gemclean-memlimit.md`).
- GeMClean: a Stokes I run keeps only each channel's active visibilities and weights, sorted, after
  its PSF (as the polarisation path does): case I (E2-N, 4096² multiscale, 8 channels) peaks at 37.9
  GB instead of 40.2 (0.944 ×), wall 0.993 ×, images byte-identical (#32, `research/gemclean-mem-32b.md`).
- GeMClean: a single-image run (one channel out, as every self-calibration image) also keeps only the
  active visibilities and weights, sorted, after its beam: the default `rang-core selfcal` on the E2
  pilot copy of the self-calibration grid (4096², `-j 8`, 63 % of cells flagged) peaks at 7.53 GiB
  instead of 9.30, within the default `data.memory_limit_gb: 8`; images and gain stores byte-identical.
  GeMClean still reads no memory limit; a lightly flagged MS of that size needs about 11 GB (estimate)
  (#34, `research/selfcal-mem-34.md`).

#### Light curves

- **Behaviour change: `rang-core lightcurve` now uses unit weights by default** (`--weights unit`:
  every correlation weighs 1, flags still applied, as `gemclean -unit-weights`). Every flux, σ_meas,
  snapshot and candidate of a run without `--weights` changes on a Measurement Set whose weights
  are not all equal. `--weights ms` (the MS's WEIGHT_SPECTRUM, else WEIGHT) reproduces earlier
  outputs byte for byte. Why: on E2-A's ESO137 scan 10 unit weights cut the snapshot rms by 28 %
  and the residual's offsets at forced positions from up to 1.19 to at most 0.15 mJy (#9,
  `research/ts-p3.md`, `research/ts-p4.md`).
- `rang-core lightcurve --channels-out M`: dynamic spectra, the DFT flux per interval in M equal
  channel groups; `--weights unit|ms` (#9, `research/ts-p2.md`, `research/ts-p3.md`).

#### Direction-dependent calibration

- Direction-dependent calibration in the library (#15; no pipeline stage calls it yet):
  `rang.cal_gain.solve_dd`, QuartiCal 0.2.7's `diag_complex` DD solve ported to Rust (parity 7e-16 on
  P1-P4) and its `phase` term (`calmode="p"`, QuartiCal's last-direction quirk kept by default,
  `research/dd3b-flux-pin.md`); `rang._core.multiscale_image`; and `rang.dd_facets`, the owner's
  convention (beam in the model, catalogue pins kept, facets below half the nominal beam reported, or
  merged into direction 0 with `low_beam="exclude"`; `research/dd15-beam-gate.md`). On the real ESO
  137-006 subset the facet DD path reads at oracle level against QuartiCal 0.2.7 + WSClean 3.7 (ρ 0.994
  and 0.997), and DD lowers the held-out residual to 0.69 × DI's; Jacobi matches QuartiCal's
  iteration counts exactly (`research/dd16-real.md`).
- `rang.cal_gain.solve_dd(..., direction_update="gauss-seidel")` (`diag_dd::DirectionUpdate::GaussSeidel`,
  the extension's `cal_gain_solve_dd(..., direction_update=1)`): an optional Gauss-Seidel sweep over
  directions in the direction-dependent `diag_complex` kernel, each direction updated from the
  residual after the ones before it, then the flag ladder on every gain. DD9 found QuartiCal's
  Jacobi DD update linearly unstable at the solution on a deep off-axis sky; the sweep is stable
  there. `ap` only; no QuartiCal counterpart. The default (`"jacobi"`) is unchanged, bit for bit
  (#15, `research/dd10-gs.md`).

#### Clusters and shared hosts

- `tools/heavy_lock.py run` exports `RAYON_NUM_THREADS`, `OMP_NUM_THREADS`, `MKL_NUM_THREADS` and
  `OPENBLAS_NUM_THREADS` equal to the hold's slots where the command leaves them unset, also into WSL
  (`RANG_HEAVY_THREADS_SET` records them); explicit settings above the hold run with a warning;
  `status` marks CPU OVER. Measured: 1.96 cores at 2 slots. `rang.check` sizes pytest workers to the
  hold (#67, `research/lock-threads.md`).
- `tools/heavy_lock.py` lends idle booked CPU: shared holds measure their own sustained use (peak of 1-minute
  means over 10 minutes, reaped children included) and the host's, and a shared ticket whose booking does not
  fit may start on the measured gap within a margin, the host's cores and an overbooking cap
  (`RANG_HEAVY_LEND_MAX`, 0.25; 0 turns it off). Memory is never lent. `run --no-lend` for timing runs; holds
  and waiters of older copies neither lend nor borrow (`research/lock-lend.md`).
- `tools/heavy_lock.py lend <pid>` and `lend --off` turn lending on or off for a running hold (a
  detached meter; memory is never lent). `run` keeps its hold until the job's process group is empty
  and forwards signals to it, so a job's children no longer outlive its booking.
- `rang-core spool submit | status | stop` (`rang.core_launch`): start the workers of the spool
  executor (`data.executor: spool`) as a Slurm job array (`sbatch --array`), a PBS Professional /
  OpenPBS array job (`qsub -J`), a Torque array job (`qsub -t`, untested) or local processes;
  follow them and stop or cancel them. Spool workers record their scheduler job ids and print their
  CPU-seconds on exit. On Slurm 24.11 and OpenPBS clusters in containers, flag, calibrate and apply
  are bit-identical to one process, with a cancelled worker or a killed node recovered by the
  lease. How-to: `docs/howto/cluster.md` (#4, `research/multinode-2.md`).

#### Project and documentation

- Dev fixtures (`tools/dev_fixtures.py`, `tools/dev_bench.py`, `docs/agents/dev-fixtures.md`): frozen
  cuts of UHF D (dev-smoke, dev-cal, dev-img-3k, dev-img-replay) that time a change on main and a
  branch and hash every MS file after each stage; dev-smoke runs end to end in about 4 minutes on 6
  threads, two main runs byte-identical over 635 files.
- Verification (`AGENTS.md`, owner 2026-11-30): a frozen note, an oracle and a full-size run are for
  releases and scientific claims only. Speed-ups, I/O, memory, refactors and formats merge on the test
  suite plus byte-identical outputs (or a written tolerance) on a small cut, timed on that cut.
- A per-file licence register (`research/results/mit-relicense-audit/files.csv`), enforced by
  `tests/test_licence_register.py`; GPL headers corrected on `meerkat.py` and `reweight.*`.
  `tools/githooks/pre-push` (`tools/prepush_check.py`) refuses a push that CI would fail on an
  unindexed research note, a missing SPDX line or ruff.
- The Galactic Centre tutorial (`docs/tutorials/galactic-centre.md`, `examples/gc-mosaic/`): the SARAO
  archive to a Heywood et al. (2022)-style mosaic, measured on RCW 41 (MMGPS-L block 1658556374, 16
  ten-minute snapshots, 1GC and one 4,096² image per pointing): `rang-core run` 8:40:56 on nash at 7
  slots, peak 45.9 GiB; 14 contiguous pointings mosaicked, 6,849 × 7,840, robust σ 42 µJy/beam;
  spokes and ripples remain without self-calibration (`research/gc-mosaic-tutorial.md`).

## 0.4.0 (2026-11-22)

0.4.0's question is whether learned stages can sit inside the chain without changing a single classical
result, and whether any of them earns its place (`research/dl-plan.md`, `research/v040-plan.md`). The
first part is met: every learned path is `off` by default, bit-identical to 0.3.0 on 60 configurations
× 5 stages. The second is not: no learned stage passed its frozen gates, so no weights ship.

### Highlights

- **The learned-stage contract ([#38](https://github.com/gijzelaerr/rang-core/issues/38))**: a `learned:` key on every stage. Weights come as ONNX files
  with a `rang.learned/1` header, and a mode runs only if its frozen gates passed, unless forced.
  rang's own interpreter runs them (`Conv` and `Relu` only, pure Rust, +49,664 B): 0.852 s at 1 thread
  and 0.166 s at 8 for 128 planes, within 2.4e-5 of PyTorch, bit-identical at 1-16 threads. See
  `docs/learned.md`.
- **A SARAO data factory ([#39](https://github.com/gijzelaerr/rang-core/issues/39))**: 219 L-band scans of 9 capture blocks registered with SHA-256
  manifests; 140 scans labelled by the rang Tricolour port, Tricolour 0.2.1 and AOFlagger 2.13.0
  (52 GB). Weights trained on them are CC BY 4.0, with SARAO's acknowledgement.
- **A retrain procedure for agents ([#46](https://github.com/gijzelaerr/rang-core/issues/46))**: `docs/agents/retrain-a-stage.md`, frozen rules, a
  held-out configuration (1k channels, block 1735892129), and a dry run on F5 that found and fixed
  13 gaps.
- **`rang-core watch`**: liveness of runs, spools and output directories, without touching them.
- **Fixes**:
  - K under `refantmode: flex` solves an antenna with no unflagged baseline to the reference
    ([#53](https://github.com/gijzelaerr/rang-core/issues/53); truth within 1e-6 ns).
  - GeMClean multiscale drops a scale whose convolved PSF has no positive peak, instead of stopping
    ([#54](https://github.com/gijzelaerr/rang-core/issues/54); images byte-identical where nothing is dropped).
  - `-memory-report` now covers the joined-channel path ([#32](https://github.com/gijzelaerr/rang-core/issues/32)).
  - The heavy lock counts CPU inside WSL and audits resident memory against bookings.
- **Measured, nothing shipped**:
  - F5 and F6 flaggers: F ([#40](https://github.com/gijzelaerr/rang-core/issues/40)). F6's SARAO validation passes every gate in both classes; it fails
    on the F4-era LUNO and ESO137 sets.
  - Gain-solver warm starts, stage 2: null ([#41](https://github.com/gijzelaerr/rang-core/issues/41); 8-15 % of iterations).
  - Learned clean masks, stage 6: null ([#43](https://github.com/gijzelaerr/rang-core/issues/43); 19-20 % fewer convolutions, 0 of 5 cases at equal
    quality).
  - Learned minor-cycle proposals, step 0: F ([#42](https://github.com/gijzelaerr/rang-core/issues/42); false flux +0.07 to +0.12 against +0.01).
  - `apply` with `calwt`: null ([#48](https://github.com/gijzelaerr/rang-core/issues/48); 4 % worse on E2-N).
  - GeMClean's beam spectra on disk: 0.811 × memory at 1.140 × wall, not adopted ([#32](https://github.com/gijzelaerr/rang-core/issues/32)).

### Known limitations

- **No learned stage passed, so no weights ship and every `learned:` mode needs your own weights file**
  (and `force: true` without passed gates). DL6's agent test (a fresh agent retrains a passed stage
  from the procedure alone) therefore did not run ([#46](https://github.com/gijzelaerr/rang-core/issues/46)).
- **#42 step 1** (learned minor-cycle proposals on real data): outcome F. On the four gated MeerKAT
  skies the learned proposal P is outside the tolerance for all three seeds (relative L2 1.22-1.79 × W1's)
  and slower than the best classical setting W\* (minor cycle 1.10-1.93 ×); `research/dl4b-step1.md`.
- **WSClean 3.8 is 6-23 % slower than 3.7 at `-j 1` on the minres path** ([#47](https://github.com/gijzelaerr/rang-core/issues/47)): GeMClean's
  coarse imaging now leads WSClean at one thread on S1, S2, S3 and H4. At 16 threads, and without
  minres, the two versions are level.
- **GeMClean's memory is 7.4 × WSClean 3.7's on E2-N joined IQUV at 2048², and 3.6 × on Stokes I
  multiscale at 4096²** (10.43 / 1.41 GB; 40.2 / 11.0 GB; [#32](https://github.com/gijzelaerr/rang-core/issues/32), `research/gemclean-mem-32.md`).
- 0.3.0's limitations still hold (below), apart from those listed as fixed here.

### Issues

Milestone v0.4.0, and the other issues touched since 0.3.0, from `gh issue list -R
gijzelaerr/rang-core` on 2026-11-22. Open issues are moved at the tag, as each outcome says.

| # | Title | Outcome | Note |
| --- | --- | --- | --- |
| 1 | Fast supervised flagger | progressed: F5 and F6 results posted to Landman; F7 drafted for v0.5.0 | [f6-flagger.md](https://github.com/gijzelaerr/rang-core/blob/main/research/f6-flagger.md) |
| 12 | GPU gridding in GeMClean | closed 2026-11-17: limitation (GPU 18-52 % slower at `-j 16`; code on branch `gpu-grid`) | [gpu-grid.md](https://github.com/gijzelaerr/rang-core/blob/main/research/gpu-grid.md) |
| 24 | CLEAN against RML/learned imagers | progressed: pfb sara also worse than GeMClean at upstream's own preset (N2, 5.05 ×) | [rml-gap.md](https://github.com/gijzelaerr/rang-core/blob/main/research/rml-gap.md) |
| 28 | Close-to-threshold stop rule | closed 2026-11-18: `-stop-tolerance 0.02` the default (shipped in 0.3.0) | [stop28-default.md](https://github.com/gijzelaerr/rang-core/blob/main/research/stop28-default.md) |
| 32 | GeMClean joined-IQUV memory | progressed: E2-N profile, memory report on the joined-channel path; spectra spill not adopted (time) | [gemclean-mem-32.md](https://github.com/gijzelaerr/rang-core/blob/main/research/gemclean-mem-32.md) |
| 34 | Self-cal scan-long solve memory | moved to v0.5.0 (GeMClean's share is #32's) | [selfcal-memory.md](https://github.com/gijzelaerr/rang-core/blob/main/research/selfcal-memory.md) |
| 37 | DL0: literature and cost profile | closed 2026-11-20: done (selfcal minor cycle and resyncs 63-65 % of selfcal) | [dl0-profile.md](https://github.com/gijzelaerr/rang-core/blob/main/research/dl0-profile.md) |
| 38 | DL1: contract, weights format, registry | closed 2026-11-20: done (own ONNX interpreter, gates I1-I5 pass) | [dl1-contract.md](https://github.com/gijzelaerr/rang-core/blob/main/research/dl1-contract.md) |
| 39 | DL2: training-data factory | closed 2026-11-20: stage 1 shipped (219 scans registered, 140 labelled) | [dl2-data.md](https://github.com/gijzelaerr/rang-core/blob/main/research/dl2-data.md) |
| 40 | DL3: F5 flagger | F5 and F6 F; nothing ships; F7 for v0.5.0 | [f6-flagger.md](https://github.com/gijzelaerr/rang-core/blob/main/research/f6-flagger.md) |
| 41 | DL4a: gain-solve warm start | closed 2026-11-20: null (8-15 % of iterations; no network pilot) | [dl4a-screen.md](https://github.com/gijzelaerr/rang-core/blob/main/research/dl4a-screen.md) |
| 42 | DL4b: minor-cycle proposals | step 0 F; step 1 F | [dl4b-step0.md](https://github.com/gijzelaerr/rang-core/blob/main/research/dl4b-step0.md), [dl4b-step1.md](https://github.com/gijzelaerr/rang-core/blob/main/research/dl4b-step1.md) |
| 43 | DL4c: mask, quick-look, settings | closed 2026-11-22: stage 6 null, stage 9 headroom only, quick-look not started | [dl4c-mask.md](https://github.com/gijzelaerr/rang-core/blob/main/research/dl4c-mask.md) |
| 44 | DL4s: one-day screenings | moved to v0.5.0 | |
| 45 | DL5: combined learned selfcal | moved to v0.5.0 (needed a DL4 pass) | |
| 46 | DL6: retrain-a-stage procedure | procedure and dry run done; the agent test waits for a passed stage | [dl6-retrain.md](https://github.com/gijzelaerr/rang-core/blob/main/research/dl6-retrain.md) |
| 47 | WSClean 3.8 rebaseline | closed 2026-11-22: done (parity holds; 3.8 slower at `-j 1` minres) | [wsclean38-rebaseline.md](https://github.com/gijzelaerr/rang-core/blob/main/research/wsclean38-rebaseline.md) |
| 48 | Native L0 weights (`calwt`) | null: default stays `false` | [apply-calwt.md](https://github.com/gijzelaerr/rang-core/blob/main/research/apply-calwt.md) |
| 53 | K drops an antenna without a baseline to the refant | closed 2026-11-21: fixed (`refantmode: flex`) | [k-refant-53.md](https://github.com/gijzelaerr/rang-core/blob/main/research/k-refant-53.md) |
| 54 | Multiscale stops on a scale without a positive PSF peak | closed 2026-11-21: fixed (scale dropped with a warning) | [gemclean-54.md](https://github.com/gijzelaerr/rang-core/blob/main/research/gemclean-54.md) |

### Changes since 0.3.0

- **WSClean 3.8 rebaseline ([#47](https://github.com/gijzelaerr/rang-core/issues/47))**: GeMClean's WSClean statements re-measured against 3.8 (`research/wsclean38-rebaseline.md`). Parity, the mask and the multiscale results hold. The speed table changes only at one thread with coarse gridding, where WSClean 3.8's `minres` is 6-23 % slower than 3.7's. `tools/oracles/wsclean-native/Dockerfile` builds 3.8 (`--build-arg WSCLEAN_TAG=v3.8`, `cmake --install` and `ldconfig` for its FetchContent shared libraries, dependency commits in `/wsclean-deps.txt`); `examples/oracle_wsclean_clean.py run --image` selects the WSClean image.
- **Learned stages, contract and interpreter ([#38](https://github.com/gijzelaerr/rang-core/issues/38))**: a `learned:` key on every stage (`mode: off` by
  default, propose, settings, replace; `off` bit-identical on 60 configurations × 5 stages), ONNX
  weights files with a `rang.learned/1` header, refusal by gates, header and envelope with an explicit
  `force`, and receipts. rang's own ONNX interpreter (`Conv`, `Relu`; pure Rust, +49,664 B in the
  extension) is the reference runtime: PyTorch agreement 8.6e-6 (F3) and 2.4e-5 (F4), bit-identical at
  1-16 threads; the hand-written kernel is its fast path, within 1.1e-5. Final timing, 128 planes: the
  interpreter takes 0.852 s at 1 thread and 0.166 s at 8 (kernel 0.881 / 0.142 s, tract 4.59 / 1.00 s);
  no runtime crate passed the frozen gates (tract +20.4 MB against 8 MB). See `docs/learned.md`.
- **Data factory for learned stages ([#39](https://github.com/gijzelaerr/rang-core/issues/39))**: 219 SARAO L-band scans of 9 capture blocks registered
  with SHA-256 manifests, and 140 training and validation scans labelled by the rang Tricolour port,
  Tricolour 0.2.1 and AOFlagger 2.13.0 (52 GB). Weights trained on these data are CC BY 4.0 with
  SARAO's acknowledgement (owner, 2026-11-20).
- **F5 supervised flagger ([#40](https://github.com/gijzelaerr/rang-core/issues/40)): no weights shipped.** Targets: outcome F (R1 1.000 against
  Tricolour's 0.865 and cost C1 0.365-0.409 pass, but R5, G-drop, R2 H2 and G-sub outer32 fail).
  Calibrators: stopped at the label audit (Stop-L), and a post hoc arm also failed (F).
- **F6 flagger (#40): F, no weights shipped** (`research/f6-flagger.md`). Hybrid positives lift R5
  from F5's 0.338 to 0.98-0.996; antenna-dropout training passes G-drop on every SARAO and LUNO set;
  every SARAO validation scan passes every gate in both classes. Failed on F4-era data: calibrators
  R3 16.9 × T on LUNO MAIN_7 (T flags 45 × fewer cells there than on SARAO), targets G-drop 0.350 at
  8 antennas and outer32 R3 1.94 on ESO137. No held-out set read; F7 drafted for v0.5.0.
- **DL4a, classical warm starts for the gain solver ([#41](https://github.com/gijzelaerr/rang-core/issues/41)): null.** A one-day screening found warm
  starts saving 8-15 % of iterations, so no network pilot followed. The optional gain start
  (`diag::solve_from`) is bit-identical without a start.
- **DL4b, a learned deconvolution step ([#42](https://github.com/gijzelaerr/rang-core/issues/42) step 0): outcome F.** An iterated mode-P CNN, tested
  once on 270 regenerated ASTRODECONV2019 fields, gave false flux +0.07 to +0.12 against +0.01, and
  4-7 inversions against 3. Nothing ships.
- **Retraining a passed learned stage for another configuration ([#46](https://github.com/gijzelaerr/rang-core/issues/46))**:
  an agent procedure (`docs/agents/retrain-a-stage.md`, skill `retrain-a-stage`) with frozen rules
  (`research/dl6-retrain.md`). The held-out configuration is 1k channels (block 1735892129, scans 23
  and 25 unread). The dry run on F5 ran every step and found 13 gaps in the procedure, now fixed. The
  agent test waits for a stage that passes.
- **DL0 ([#37](https://github.com/gijzelaerr/rang-core/issues/37))**: literature verdicts and the selfcal cost split (GeMClean minor cycle
  and resyncs 63 % (E2-A) and 65 % (E2-N) of selfcal, major cycles 1.6-2.3 %).
- **DL4c, learned clean mask ([#43](https://github.com/gijzelaerr/rang-core/issues/43)): null.** Masking from cycle 1 needs 19-20 % fewer
  convolutions on real E2-N scans and 41-56 % fewer on simulations, but 0 of 5 cases reach equal
  quality. Stage 9 (settings): headroom, nothing trainable now; quick-look not started.
- **GeMClean memory, phase 4 ([#32](https://github.com/gijzelaerr/rang-core/issues/32))**: `-memory-report` covers the joined-channel path.
  E2-N profile against WSClean 3.7: 7.4 × on joined IQUV (2048²), 3.6 × on Stokes I multiscale
  (4096²). Beam spectra in the `-reorder` file give 0.811 × memory at 1.140 × wall, over the frozen
  1.10, so they are kept as a patch, not merged.
- **GPU gridding ([#12](https://github.com/gijzelaerr/rang-core/issues/12)): closed as a limitation.** GPU 18-52 % slower than the CPU at
  `-j 16`; the code stays on branch `gpu-grid`.
- **`rang-core watch PATH...`** shows each stage's status and time and whether its process is still
  alive. It also lists spool tasks and worker heartbeats, receipts, the newest file and the last log
  line; options `--once`, `--json` and `--interval`. It watches run directories, spool directories or
  any output directory without changing them. It shows liveness, not progress
  (`research/live-view-scope.md`).
- **K with `refantmode: flex` ([#53](https://github.com/gijzelaerr/rang-core/issues/53))**: an antenna with no unflagged baseline to the reference is
  solved through other baselines (a fallback centre plus hops): truth within 1e-6 ns, CASA within
  0.0016 ns p95, and bit-identical where the reference's baselines are present. `strict` keeps CASA's
  rule.
- **GeMClean multiscale ([#54](https://github.com/gijzelaerr/rang-core/issues/54))**: an automatic scale whose PSF-convolved peak is not positive (about
  n / 2.5 px on sparse coverage) is dropped with a warning, and listed as `dropped_scales` in the
  report, instead of stopping the run. With nothing dropped, all 45 FITS of a 4096², 8-channel run are
  byte-identical to before. (radler keeps such a scale with gain g / peak.)
- **`apply` with `calwt` ([#48](https://github.com/gijzelaerr/rang-core/issues/48)): null.** It equals CASA's applycal to 1e-6 but is channel-flat by
  CASA's rule, and on E2-N it is 4 % worse than raw weights. The default stays `false`.
- **Heavy lock**: `tools/heavy_lock.py status` now counts CPU inside WSL for holds launched through
  `wsl.exe`. A WSL busy loop now reads 1.0 core, where it read 0.0 (IDLE). It also shows each hold's
  resident memory, summed over its process tree, against the booked GB, and flags holds over their
  booking with `OVER`.

## 0.3.0 (2026-11-19)

0.3.0's question is "can I trust the images and polarisation on my own native data, and drive it from an
agent?" (`research/roadmap.md`, v0.3.0). Its "done when" rows and their evidence are in
`research/v030-readiness.md`; the release review is `research/v030-review.md`.

### Highlights

- **Native MeerKAT data runs end to end**: SARAO 1735268787 (L band) through flag, calibrate, apply, image
  and self-calibration, rc 0; 17 of 25 frozen rows met against CASA (limitations below).
- **Against CARACal's shipped strategy on LUNO (E3-B)**: rang 6,195 s against CARACal 6,926 s, 3C 286
  |Δp| ≤ 0.03 points, Δχ ≤ 0.22°.
- **GeMClean stops earlier by default**: `-stop-tolerance 0.02` saves a mean 1.125 major cycles on 8 of 8
  blind skies (issue #28). `-reorder` is the default with joined polarisations (issue #32).
- **Self-calibration fits in 8 GiB**: scan-long Sp/Sa solves are streamed, 3.6 GiB peak against 35 GiB,
  bit-identical, 9-41 % more wall (issue #34).
- **Opt-in CASA `calwt` weighting** for Xf, K, G, Gpol, KCROSS and Df: the Xf gap to CASA drops from
  0.054-0.065° to 0.012° (issue #33).
- **New**: `rang-core lightcurve` (residual snapshot light curves, issue #9); an MSv4 read path
  (`rang.msv4`, bit-identical on 9 MSs, issue #5); a `spool` executor prototype for multi-node runs
  (bit-identical; 4.67 × with 8 workers on one host, issue #4); an MCP server through which an agent runs the whole chain (issue #27).
- **Measured null or negative, so no default changed**: SDm03 as the imaging default (#13); GeMClean's
  auto-mask cycle gap, which is WSClean's fast sub-minor loop (#36); the multiscale compact-source excess
  (+9 to +18 µJy, in WSClean too, #23); the GPU gridder (not faster at `-j 16`, #12); the trained flagger
  (F4 stopped on its cost gate, #10); self-calibration defaults (#6).

### Known limitations

- **Native MeerKAT data (E2-N, issue #7): not met as frozen, 17 of 25 rows.** SARAO 1735268787, L band, observatory-phased: rang runs all five stages end to end (rc 0). Missed: 3a (73 of 2.28e9 flag cells), Xf p95 (2.085° against 2.0°), the K/G/B composites, 3c (dirty L∞; compact scatter 2.7 % against 1 %), the J1744−5144 χ and the target's compact-source scatter (13.3 % against 1.5 %). The data are observatory-phased, so K, KCROSS and Xf are near-null and their real-size solve is untested. The CASA reference flagged 19 of 62 antennas in its delay solve because the oracle set-up gave CASA's solves the flags from after rang's calibrate-stage `extendflags`, not the flags rang solved on. That leaves those antennas no unflagged baseline to the reference antenna. The K-downstream misses are therefore partly an oracle defect; a corrected CASA rerun is in progress (`research/e2n-followup.md`) (`research/e2n-native.md`).
- **The comparison with CARACal on E2-A (E3-A) is not in this release.** Its timed passes were running on
  the release date (rang pinned to 16 cores, then CARACal's shipped strategy); the result follows in
  `research/e3-caracal.md` and in 0.3.1. E3-B is measured (CARACal 6,926 s against
  rang 6,195 s on LUNO, 3C 286 |Δp| ≤ 0.03 points, Δχ ≤ 0.22°; `research/e3-caracal.md` 10.16-10.17 on
  branch `e3-caracal`).
- **`-stop-tolerance 0.02` on the pipeline's `-auto-threshold 3` path is not measured** (issue #28,
  `research/stop28-default.md`): the default switch rests on runs with absolute thresholds; the GeMClean
  benchmark and the E2/E5 image archive gates are re-read at the next archive run.
- **χ is stated as a limit, not gated** (issue #14, `research/chi-offset.md` section 11). On LUNO's 3C 286
  the RM-corrected χ(λ²=0) is 29.4°, 3.6° from 33°, with rang equal to CASA; under the frozen absolute
  limit the test failed by 0.47° and 2.31°. No absolute χ claim is made. On LUNO's calibrator product use
  FEED's receptor angle 0, not CARACal strategy 1's −90 (the fitted angle is +8.2°): a per-product
  configuration note. A frozen follow-up with an RM term in the 3C 286 model is for later.
- **Xf differs from CASA by 0.054-0.065° by default** (median, held-out 3C 286 simulations, limit 0.05°).
  The cause is CASA's `calwt` weighting of the Xf solve (issue #33, `research/xf-gap.md`);
  `calibrate.xf_calwt: true` takes the gap to 0.012° (0.021° averaged). It stays off by default, as do the
  other solve types' `*_calwt` keys (`research/calwt-terms.md`).
- **Multiscale CLEAN over-estimates compact sources** (issue #23, `research/multiscale-flux-fix.md` 8.1,
  measured null): under natural weighting on DF5-O's array a median +9 to +18 µJy excess on sources
  ≥ 20σ_ap, in WSClean 3.7 and GeMClean alike. No setting tested passes on both fields. Automatic scales
  (no `-multiscale-scales`) come nearest (+11.0 / +9.05 µJy); Högbom is unbiased (−4 µJy) at 7-11 % higher
  residual RMS. No default changes.
- **With multiscale, a FITS mask confines component centres, not flux** (issue #35,
  `research/gemclean-ms-mask.md`), as in WSClean 3.7. Large scales centred in small mask islands take up
  extended emission outside the mask. Cleaned deep (about 1.6σ), both imagers can diverge. Use Högbom
  when nothing may be cleaned outside the mask.
- **Joined polarisations peak on the linear sum** (issue #22, `research/v030-readiness.md` section 4), as
  WSClean 3.7 and radler (!238, merged 2026-11-16, unreleased) do: with `-pol QU -join-polarizations`,
  components whose Q and U cancel are not cleaned, in either imager. `-squared-channel-joining` stays
  refused.
- **The imaging floor is attributed in part** (issue #13; `research/floor-3.md`, `floor-4.md`,
  `floor-5.md`, `floor-6.md`). Steady antenna gains are its main cause (share 0.83 under imaging-floor's
  full criterion): on floor-3's subset of the pilot one phase-only self-calibration round takes the floor
  from 1,073 to 379 µJy. Of the 379 µJy left (8.6 × thermal), deconvolution depth and spectral modelling
  are confirmed on a held-out scan (D_h 0.201 and 0.474); masked Högbom to 0.3 mJy after the round
  (SDm03) explains 0.717 of the held-out excess. SDm03 as the imaging default is "not yet": it fails the
  WSClean oracle on reserve scan 4, so the default stays A0 and #13 is closed (`research/sdm03-default.md`).
  That oracle failure rests on WSClean's fast sub-minor loop leaving 1,096 pixels above its own stop
  (issue #36, closed null, `research/automask-cycle.md`); oracle runs comparing cycle counts or residual
  excess now use WSClean's `-no-fast-subminor`.
- **Self-calibration defaults are unchanged** (issue #6, `research/selfcal-defaults.md`): on the pilot the
  best cell of the frozen grid (two phase rounds at 600 s) scores 0.905 against the default's 0.892, less
  than the frozen 0.05 margin. More rounds, longer first intervals and a phase-only first round do not
  meet the truth gate on simulation (`research/selfcal-arms.md`).
- **Image gate 3c is not met on the cleaned images** (E2-B with the mask: compact scatter 1.18 % against
  1 %; E2-A: dirty 5.0e-3 of the peak, compact scatter 3.6 %, target scatter 4.3 %, ratios falling with
  radius as 512- against 4,096-channel smearing predicts; `research/e2b-misses.md` 9.29,
  `research/e2-acceptance.md` 9.13-9.14). E2-A is not passed as frozen.
- **E2-A's K1 G1 B1 composite (gate 3b) is a documented limitation with its cause**
  (`research/e2a-3b-k.md`, coordinator decisions 2026-11-17): CASA's K estimator is biased against
  simulated truth (1.1e-4 ns noise-free, about 5 × rang's error with noise), and the subset's 1.1e-3 is
  one G1 solution that CASA flags by its `minsnr` and rang keeps. With rang's K shared, CASA's composite
  is 4.1e-5 / 4.0e-3. A shared 3.7e-4 to 5.7e-4 noise-free floor is not located yet.
- **E2-B's 1830−211 χ (|Δχ| up to 13° at p of 0.02-0.06 %), transfer χ and leakage (0.30 %)** stay as in
  0.2.0 (`research/e2b-misses.md` sections 5-7).
- **GeMClean memory and temporary files with joined polarisations** (issue #32,
  `research/gemclean-memory3.md`): `-reorder` is now the default with `-join-polarizations`; it writes
  temporary files beside `-name` (or in `-temp-dir`), about 28 GB on 115,000 rows of 4,096 channels in
  IQUV, and a killed run leaves them (`-no-reorder` keeps everything in memory). With the default
  self-calibration on the E2 pilot GeMClean peaks at 9.3 GiB, above the default `data.memory_limit_gb` of
  8 (issue #34, `research/selfcal-memory.md`).
- `flagdata` mode `tfcrop` is still refused (`research/v8-tfcrop.md`, `research/v8c-tfcrop-poly.md`), and
  no trained flagger ships: F4 stopped on its calibrator cost gate (issue #10, `research/f4-flagger.md`).
- The GPU gridder is not merged: at `-j 16` it is not faster than the CPU path (f64 18-52 % slower; f32
  up to 9 % slower and failing gate 1; issue #12, `research/gpu-grid.md`).
- A run directory made by 0.2.0 resumes "done" stages by their configuration hash; rerun with
  `--force all` to get 0.3.0's parallactic angles and imaging weights.
- Strategy, sky-model and mask files enter a stage's configuration hash by path, not by content
  (`research/v030-review.md` E5-21): after editing one in place, rerun that stage with `--force`. Hashing
  the contents would change every stage hash once, so it waits for a release that may do that.
- **Licence** (`docs/licence.md`, `research/mit-relicense-audit.md`): the package is `GPL-3.0-only`.
  GeMClean's automatic mask, joined peak finding, multiscale CLEAN and polarisation normalisation follow
  radler (LGPL-3.0-only), and WSClean's README says "version 3" without "or any later version"; while they
  are in it, the extension `rang._core` is conveyed under the GPL, version 3 only. ra-ng's own files are
  MIT; the files translated or derived from GPL or LGPL code keep their GPL lines.
  `THIRD-PARTY-NOTICES.txt` lists the upstreams.

### Issues

Every gijzelaerr/rang-core issue touched since v0.2.0 (2026-11-14), from
`gh issue list -R gijzelaerr/rang-core --state all -L 60` on 2026-11-19. "Closed" gives the date it was
closed on GitHub; the owner closes the rest at the tag, as each outcome says.

| # | Title | Outcome | Note |
| --- | --- | --- | --- |
| 1 | Fast supervised flagger (F2) | progressed: Landman's review answered, F4's result posted; F5 proposed, not frozen | [f5-flagger.md](https://github.com/gijzelaerr/rang-core/blob/main/research/f5-flagger.md) |
| 2 | v0.2.0 release tracking | closed 2026-11-14; its carry-overs are 0.3.0's first rows | [v030-readiness.md](https://github.com/gijzelaerr/rang-core/blob/main/research/v030-readiness.md) |
| 3 | Multi-node stage 1: chunk task API | progressed: chunk tasks run multi-process, bit-identical | [chunk-task-api.md](https://github.com/gijzelaerr/rang-core/blob/main/research/chunk-task-api.md) |
| 4 | Multi-node stage 2: a multi-node executor | progressed: `data.executor: spool` prototype, bit-identical, S(8) 4.67 on nash | [multinode-executor.md](https://github.com/gijzelaerr/rang-core/blob/main/research/multinode-executor.md) |
| 5 | MSv4 / xarray-ms interoperability | progressed: `rang.msv4` read path, bit-identical on 9 MSs | [msv4-interop.md](https://github.com/gijzelaerr/rang-core/blob/main/research/msv4-interop.md) |
| 6 | Self-calibration beyond model absorption | closed 2026-11-17: limitation (defaults unchanged under the frozen grid) | [selfcal-defaults.md](https://github.com/gijzelaerr/rang-core/blob/main/research/selfcal-defaults.md) |
| 7 | Native MeerKAT data (E2-N) | limitation: not met as frozen, 17 of 25 rows; stays open | [e2-acceptance.md](https://github.com/gijzelaerr/rang-core/blob/main/research/e2-acceptance.md) |
| 8 | Open CASA tasks | progressed: V8b's fixed-rule modes at parity, FLAG_ROW 9/9; tfcrop still refused | [v8b-flagdata.md](https://github.com/gijzelaerr/rang-core/blob/main/research/v8b-flagdata.md) |
| 9 | Time series P1: residual snapshot light curves | progressed: `rang-core lightcurve` | [ts-p1.md](https://github.com/gijzelaerr/rang-core/blob/main/research/ts-p1.md) |
| 10 | Trained flagger (F4) | closed 2026-11-17: limitation (stopped on the calibrator cost gate; weights not shipped) | [f4-flagger.md](https://github.com/gijzelaerr/rang-core/blob/main/research/f4-flagger.md) |
| 11 | UHF band | progressed: scoping note; out-of-L-band warning | [uhf-scope.md](https://github.com/gijzelaerr/rang-core/blob/main/research/uhf-scope.md) |
| 12 | GPU gridding in GeMClean | closed 2026-11-17: limitation (not faster at `-j 16`; research only, code not merged) | [gpu-grid.md](https://github.com/gijzelaerr/rang-core/blob/main/research/gpu-grid.md) |
| 13 | The imaging floor | closed 2026-11-18: attributed in part; SDm03 as default not yet (no switch) | [sdm03-default.md](https://github.com/gijzelaerr/rang-core/blob/main/research/sdm03-default.md) |
| 14 | Absolute polarisation angle χ | closed 2026-11-17: limitation (stated, not gated) | [chi-offset.md](https://github.com/gijzelaerr/rang-core/blob/main/research/chi-offset.md) |
| 22 | Join polarisations on the squared sum | closed 2026-11-17: limitation (linear sum kept; upstream agrees) | [pol-join-squared.md](https://github.com/gijzelaerr/rang-core/blob/main/research/pol-join-squared.md) |
| 23 | Multiscale flux miss on compact sources | closed 2026-11-17: limitation (measured null) | [multiscale-flux-fix.md](https://github.com/gijzelaerr/rang-core/blob/main/research/multiscale-flux-fix.md) |
| 24 | CLEAN against RML/learned imagers | progressed: step 1, pfb sara worse than GeMClean on 4 of 4 gated skies | [rml-gap.md](https://github.com/gijzelaerr/rang-core/blob/main/research/rml-gap.md) |
| 27 | MCP server and agent benchmark | progressed: piece 1 met (an agent runs the chain over MCP); piece 2 is v0.6.0 | [mcp-server.md](https://github.com/gijzelaerr/rang-core/blob/main/research/mcp-server.md) |
| 28 | Close-to-threshold stop rule | closed 2026-11-18: `-stop-tolerance 0.02` the default (blind confirmation H17-H24, 8 of 8 skies, mean 1.125 cycles saved) | [stop28-default.md](https://github.com/gijzelaerr/rang-core/blob/main/research/stop28-default.md) |
| 30 | Flaky `test_confirmed_gemclean[False]` | closed 2026-11-15: fixed (job-file race; its run-state form, R-01, fixed too) | [v030-review.md](https://github.com/gijzelaerr/rang-core/blob/main/research/v030-review.md) |
| 31 | `test_waiters_acquire_in_ticket_order` flaky | closed 2026-11-15: fixed (heavy-lock ticket races) | [nash-host.md](https://github.com/gijzelaerr/rang-core/blob/main/research/nash-host.md) |
| 32 | GeMClean joined-IQUV memory | progressed: phase 3 met, `-reorder` the default with joins | [gemclean-memory3.md](https://github.com/gijzelaerr/rang-core/blob/main/research/gemclean-memory3.md) |
| 33 | Xf rang-CASA gap | closed 2026-11-17: limitation with its cause (`calibrate.xf_calwt`, opt-in) | [xf-gap.md](https://github.com/gijzelaerr/rang-core/blob/main/research/xf-gap.md) |
| 34 | Self-cal scan-long solve needs 37 GB | fixed (streamed Sp/Sa solves, 3.6 GiB); still open on GitHub, GeMClean's 9.3 GiB left | [selfcal-memory.md](https://github.com/gijzelaerr/rang-core/blob/main/research/selfcal-memory.md) |
| 35 | Multiscale with a FITS mask ignores the mask | closed 2026-11-17: no defect (centres stay inside the mask; a limitation) | [gemclean-ms-mask.md](https://github.com/gijzelaerr/rang-core/blob/main/research/gemclean-ms-mask.md) |
| 36 | Auto-mask freezes a major cycle earlier than WSClean | closed 2026-11-18: null, no defect (WSClean's fast sub-minor loop leaves 1,096 px above its stop; `-no-fast-subminor` for such oracle runs) | [automask-cycle.md](https://github.com/gijzelaerr/rang-core/blob/main/research/automask-cycle.md) |

Not touched since v0.2.0: #15-#20. Closed before v0.2.0 as duplicates: #21, #25, #26.

### Changes since 0.2.0

- Changed (`research/mk1-katdal.md`, deviation 3, post hoc 2026-11-18): the `[meerkat]` extra pins `katdal==0.24`, which no longer needs `pkg_resources` (no setuptools pin for `mvftoms.py`). Fixed: `rang.meerkat.open_mvf` opens a local archive by its Windows drive path (katdal read `C:\...` as a URL scheme `c`, with 0.23 as with 0.24).
- New (issue #33, `research/xf-gap.md`): `calibrate.xf_calwt` (default false, out of the stage hash at its default; off byte-identical). With it an Xf solve weights each cell as CASA 6.7.6.14's polcal does: the 1/SIGMA^2 weight times F(p) F(q), F the antenna's |G|^2 times its channel mean of |B|^2 per hand (CASA's `calwt` scaling by the pre-applied tables, measured on a split MS to 1e-6). The held-out 3C 286 simulation's rang-CASA Xf gap (median 0.054-0.065°) came from this weighting; with the key it is 0.012° (unaveraged) and 0.021° (averaged). The other solves are unchanged.
- New (`research/calwt-terms.md`, follow-up of #33): `calibrate.k_calwt`, `g_calwt`, `gpol_calwt`, `kcross_calwt` and `df_calwt` (each default false, out of the stage hash at its default; off byte-identical). With one on, that solve type weights its cells by CASA's `calwt` factor of the pre-applied tables that correct its data (B, G or T, each by CASA's `calcWtScale`: |G|^2, the channel mean of |B|^2), computed in a new Rust kernel (`rang.cal_apply.calwt_scale`, memory O(rows + times x antennas)). A G solve with only K, and every B solve, are unchanged by construction. Measured against CASA and simulated truth in the note; no default changes.
- Changed (issue #28, `research/stop28-default.md`, amendment 4): `gemclean` now ends the run by default when the exact peak after a major cycle is below 1.02 times the threshold (`-stop-tolerance 0.02`); the minor cycles still clean to the threshold. At the default 1e-4 accuracy on eight new blind 2048² simulated skies (the confirmation leg, H17-H24) it saved 1.125 major cycles per run on average (all 8 skies; 1 or 2 each) at the default's false flux, Q and recovery; S1-S3, H1-H8 and the three pilot runs held every check. It applies to Stokes I, separate polarisations or channels and `-fits-mask`; with `-auto-mask`, `-multiscale` or the joins it stays 0 and an explicit nonzero value is refused. `-stop-tolerance 0` restores the exact stop. Runs without the flag now end up to two major cycles earlier, and their `report.json` carries `stop_tolerance` 0.02. This includes `rang-core image` and the selfcal images (they call `gemclean` without `-stop-tolerance`), except images with an automatic mask (`image.auto_mask`, `selfcal.cleanmask_method: wsclean`) or `image.multiscale`: their images, residuals and models change. The stage configuration hashes do not (they hash the configuration only), so an image or selfcal stage finished before this change is not run again unless forced (`--force image`, `--force selfcal`).
- Changed (licence metadata, `docs/licence.md`): the package's licence expression is now `GPL-3.0-only` (pyproject, `core` and `core/py` crates, CITATION). It contains WSClean-derived code ("GPL 3", with no "or later") and radler code (LGPL-3.0-only, conveyed under GPL v3). ra-ng's own files are MIT (next entry).
- Changed (licences per file, `docs/licence.md`, `research/mit-relicense-audit.md` "Step 1 done: own code MIT"): ra-ng's own code is now MIT (`LICENSES/MIT.txt`): 436 files, 125,726 lines with `SPDX-License-Identifier: MIT` (every shipped file now has an SPDX line), and 5 files (3,730 lines) translated from BSD upstreams with `MIT AND BSD-3-Clause`. The 64 files (61,685 lines) translated or derived from GPL or LGPL code (casacore, ducc0, WSClean, radler, aocommon, schaapcommon, CASA, CARACal, Tigger, EIDOS, msutils, AOFlagger) keep their GPL lines. The package stays GPL-3.0-only while those parts are in it; the root crate `rang-sim` is MIT. Contributions take the licence of the file they change. `tests/test_spdx_headers.py` checks each line against `research/results/mit-relicense-audit/spdx.csv`.
- Fixed (issue #34, `research/selfcal-memory.md`): the default self-calibration (Sp then Sa, `solint: inf`) runs within the default `data.memory_limit_gb` of 8. An Sp or Sa solve whose solution interval does not fit is streamed (`rang.cal_stream`, Rust `cal::diag_stream`) through a scratch file beside the MS, 92 bytes per unflagged visibility, with bit-identical solutions; on the E2 pilot the scan-long solve peaks at 3.6 GiB instead of 35.4. The selfcal solves are planned at their own measured 45 bytes per cell (`CELL_BYTES["selfcal"]`, was the chain's 96). GeMClean's 9.3 GiB on the pilot is not under the limit yet.
- Investigated (issue #35, `research/gemclean-ms-mask.md`): `gemclean -multiscale -fits-mask` does not lose the mask. Every component centre stays inside it at every scale, as in WSClean 3.7. After one major iteration on simulated H4 and on the ESO 137 pilot, against WSClean: the same scales are chosen, the flux inside the mask agrees within 0.5 %, and the flux outside agrees within 0.21 Jy (2.72 Jy against 2.93 Jy). The deeper runs could not be compared because WSClean diverges on them. The flux the model has outside the mask comes from the scale shapes of centres inside it. The clean path is unchanged. Added: a test that every centre stays inside the mask at every scale, and a line on this behaviour in the `-fits-mask` help and in `image.fits_mask`.
- Notices (`research/v030-review.md` B-01, B-02): `THIRD-PARTY-NOTICES.txt` and `docs/licence.md` now
  list casacore's measures (`MCDirection.cc`, `MeasMath.cc`, `MeasTable.cc`, `MSDerivedValues.cc`,
  LGPL-2.0-or-later), which the CASA-frame parallactic angle follows, and WSClean 3.7 with radler
  `76fe4474` (LGPL-3.0-only), aocommon and schaapcommon, which GeMClean follows; each read in the
  upstream sources. The four GeMClean files that follow radler carry `GPL-3.0-or-later AND LGPL-3.0-only`.
  No casacore data table is read: the parallactic angle's Earth orientation is astropy's IERS table.
- Notices (`research/mit-relicense-audit.md` 3.2, `research/v030-review.md` 5.5): c-blosc, katdal's BSD
  text, Tricolour in `core_flag.py`, fdlibm, Tigger and codex-africanus in `formats/sky.py`, schaapcommon in
  `gemclean/input.rs`, CASA and casacore in `calmodels.py`, `apply.rs` and `flag_extend.py`, EIDOS, msutils
  (its licence statements conflict, GPL v2 against GPL-3.0-or-later: an owner decision), and the casacore storage managers the table writer translates, whose headers
  said "nothing is copied"; WSClean 3.6's `wstackinggridder.h` "GPL 3" stated exactly; the CARACal strategy
  copies in `research/results/` named with CARACal's GPL-2.0 (`research/results/CARACAL-NOTICE.md`).
- Fixed (R-02): a calibrate solve whose every solution is flagged (for one, a reference antenna whose
  baselines the strategy flags) now ends `rang-core run` with `failed: calibrate: ... wrote no
  solutions ...` and a hint (exit 1, the stage recorded as failed), not a traceback
  (`rang.cal_gain.NoSolutions`, a RuntimeError).
- Fixed (B-11, B-12): GeMClean's `-temp-dir` now also takes the joined runs' dirty-image spill files
  (`<name>-dirty-<n>.spill`); `-reorder` with one polarisation, `-reorder` with `-channel-range` or
  `-average-channels > 1`, and `-temp-dir` where it has no effect print a warning and are in `-h`.
  Images are unchanged.
- Changed (B-13): `lightcurve.json` is strict JSON; a value that is not finite (the flux of a fully
  flagged interval) is `null`, not a bare `NaN`. `lightcurve.csv` keeps `nan`.
- Fixed (B-16): `rang-core lightcurve` refuses a field with rows on a data description other than 0; it
  imaged DATA_DESC_ID 0 only, silently.
- Fixed (E5-22, E5-23, E5-24, write-back): a session that failed or was killed before writing FLAG no
  longer blocks the next one (only a session that may have written FLAG is refused, and the record of a
  written column is made before its first write); a column left half-initialised is initialised again
  after `restore_flags`; the journal is written only once the MS is open for writing, and an MS that
  cannot be written is refused before the flag backup with a clear message.

- New (`research/uhf-scope.md`, decision D6): a stage given channels outside MeerKAT L band (856-1712 MHz;
  UHF 544-1088 MHz, S band) logs one warning that only L band is validated, naming `docs/limits.md`
  (`rang.core_pipeline.band_warning`; also in `config check`). Nothing is refused and no result changes.
- Fixed (`research/v030-review.md` R-01): on Windows a run's `state.json` replace failed with
  PermissionError while another process read it, so polling `run_status` through `rang-core mcp` (or any
  reader) failed the run after a finished stage. The replace now retries for up to 10 s, as the MCP job
  files do since #30. Found by `tests/test_mcp_chain.py`, which drives the whole chain (flag, calibrate,
  apply, image, selfcal) through `rang-core mcp` on the public fixture with a scripted JSON-RPC client.
- New (issue #9, `research/ts-p1.md`): `rang-core lightcurve`, residual snapshot light curves at given
  positions (a Rust DFT kernel `rang._core.lightcurve_dft`, snapshot images and a robust rms;
  `--candidates`, `--gridder wstack --device gpu`). Checked against WSClean `-intervals-out` and an
  independent DFT on held-out simulations, under post hoc amendments 9.1 and 9.2.
- New (issue #28, `research/gemclean-stop28.md`): `gemclean -stop-tolerance e`, off by default: the run also
  ends when the exact peak after a major cycle is below (1 + e) T. Refused with auto-masks, multiscale and
  joins.
- New (issue #23, `research/multiscale-flux-fix.md`): `gemclean -multiscale-bias-reference`,
  `-multiscale-point-cap` and `-no-negative`; defaults unchanged.
- Changed (`research/ts-p1.md` section 14): GeMClean leaves FLAG_ROW rows out of the imaging-weight grid. Uniform
  and Briggs weights change where FLAG_ROW is set and FLAG is not; WSClean 3.7 counts those rows. Every
  archived G2-G9 case is bit-identical (none has such rows).
- New (issue #5, `research/msv2-edge-cases.md`): the MSv2 reader reads IncrementalStMan string and array
  columns and TiledCellStMan, and refuses per column; MSs refused before now read.
- Changed (tools, `research/nash-host.md`): `tools/heavy_lock.py` backfills past a queue head that does not
  fit (drain limit `RANG_HEAVY_DRAIN_MIN`, `run --drain`); `RANG_HEAVY_NICE` and a default Linux lock
  directory. Fixed (#30, #31): Windows sharing violations on MCP job files and heavy-lock tickets.
- New (issue #4, multi-node stage 2 step 1, `research/multinode-executor.md`): `data.executor: spool` with
  `data.spool` (an absolute directory on a filesystem every node mounts) and `data.spool_wait_s` (default 600).
  The stage writes each chunk task into the spool, workers started by any launcher (`python -m rang.core_spool
  worker DIR --threads T`: on this host, over ssh, by `srun` or by a Slurm or PBS job array) run them, and the
  stage reduces the partials in plan order as the single MS writer, so results are bit-identical to one process.
  `data.processes` is then the number of workers planned for. A worker that stops beating for 60 s has its task
  re-run elsewhere (at most 3 runs); a worker of another rang or `_core` build is refused. Partials are pickles,
  so the spool must be private to the user (refused on POSIX otherwise). Resource keys: they leave the stage hash
  unchanged. A prototype: chosen over Slurm/PBS job arrays, Dask and Ray by the comparison in that note.
- Changed (issue #32 phase 3, `research/gemclean-memory3.md`): `gemclean -reorder` is now the default when
  several polarisations are joined (`-pol` with more than one and `-join-polarizations`); `-no-reorder` keeps
  everything in memory. Its temporary files (12 B per row, channel and polarisation read plus 8 B per weighted
  visibility; about 28 GB on 115,000 rows of 4096 channels in IQUV, 9 GB on 34,000) go beside `-name` or in
  `-temp-dir`; a killed run leaves them. The joined clean also holds the models sparse and one resync work
  space for every beam. Every FITS file is byte-identical. On E2-B's joined-IQUV 8-channel 2048² runs the peak
  is 7.7 GiB on J1331+3030 and J1939−6342 (16.5-16.9 without `-reorder`) and 5.7 GiB on J1833−2103 (7.2 with
  phase 2's `-reorder`), about 5-8 % slower than `-no-reorder` (exclusive pairs: five of six 1.04-1.08 ×). `-memory-report` also lists
  the live blocks of 1 MiB or more at the heap's highest.
- New (issue #32 phase 2, `research/gemclean-memory2.md`): `gemclean -reorder` (off by default) with several
  polarisations reads each polarisation in chunks into a temporary file per output channel and keeps each
  entry's compacted visibilities in a temporary file between residuals, as WSClean's reordered files;
  `-temp-dir DIR` places them (default: the directory of `-name`). Every FITS file is byte-identical. On E2-B's
  joined-IQUV 8-channel 2048² runs the peak falls from 15.9-16.5 to 9.1 GiB (J1331+3030, J1939−6342) and from
  8.4 to 7.2 GiB (J1833−2103); about 28 GB of temporary files on the large fields.
- New (`research/calchain-floor.md`): `calibrate.k_zero_start` (default false, out of the stage hash at its
  default). K solves also run from zero delays and keep, per solution interval, the run with the lower weighted
  residual (`rang.cal_delay.solve(zero_start=True)`). The FFT start uses the refant baselines only; with a few
  cells there it can land on a sidelobe, and Gauss-Newton converges to a wrong delay: on E2-A, ID 50's K1
  interval 7 (2,335 ns against 0.11 ns; CASA's K1 holds 2,365 ns). With the key that solution is 0.121 ns on the
  real subset and nothing else moves by more than 1e-3 ns. About 10 % more K time. Off is unchanged.
- New (`research/e2a-3b-diag.md`): `calibrate.bandpass_model_divided` (default false, out of the stage hash at
  its default). B solves divide the pre-applied data by the model, which the K and G pre-applies corrupt, before
  any time average (`rang.cal_bandpass.bandpass(model_divided=True)`, `rang.cal_gain.model_divided`, CASA's
  `divideCorrByModel`). With `calibrate.average_time` and K or G varying inside B's interval this changes B; on
  E2-A's 15-antenna subset the averaged B then equals the unaveraged B to 4e-7. Off is unchanged.
- New (`research/msv4-interop.md`, #5): `rang.msv4` reads an MSv4 processing set (xradio schema 4.x, Zarr)
  into the core's row layout, behind the optional `[msv4]` extra (xarray, zarr 3, numcodecs; Python 3.11+).
  Bit-identical to the MSv2 path on xradio 1.3.1's conversions of 9 MSs; a uint8 `FLAG` (xarray-ms) is read as
  bool when it holds only 0 and 1 and refused otherwise. xarray-ms 0.5.14 drops autocorrelations by default,
  so its stores of MSs with them lack those rows; with `auto_corrs=True` all 9 are bit-identical. `CORRECTED_DATA` and `MODEL_DATA` groups,
  SIGMA-derived weights, repeated `WEIGHT` and decreasing frequencies read bit for bit; neither writer keeps
  `FLAG_ROW`, so row flags are lost in conversion. The Tricolour flag stage gives the same flags fed from MSv4
  rows as from the MSv2 (fixture scan 9); no stage reads MSv4 directly yet.
- Fixed (WSClean #208, fixed upstream by !1068, commit `ca23d835`, not yet in a release; v3.7 still has
  the old rule): `gemclean`'s theoretic beam (the start and box of the restoring-beam fit, the circular
  beam when the fit fails, the default multiscale scales, `theoretic_beam_rad` in `-report.json`) now
  keeps only visibilities whose `v`, as well as `u`, falls inside the grid; it tested `u` on both axes,
  as WSClean 3.5-3.7 do. Only coverage the grid cuts in `v` but not in `u` changes; every archived G2-G9
  case is bit-identical (`research/u5-upstream.md`). The core gridder's `w_limits` (WSClean 3.6 port)
  still tests `u`.
- New (E2-B arm A3, `research/e2b-misses.md` 9.26-9.27): `calibrate.casa_phase_weights` (default false, out of
  the stage hash at its default; needs `calibrate.average_freq`). Calmode `p` solves (Gpol, and G with
  calmode p) use CASA's phase-only datum, read from CASA's source: the pre-applied data divided by the
  model per channel with weight `w|M|^2`, averaged in time and frequency, then normalised to unit
  amplitude with the weight times the amplitude squared (`rang.cal_gain.model_divided`, `phase_only`).
  `ap` solves and every other term are unchanged; off is byte-identical.
- Changed (issue #32, `research/gemclean-memory.md`): `gemclean` with several polarisations
  (`-pol IQUV -join-polarizations`, joined channels, masks) needs about half the memory, with
  byte-identical images: polarisations are read and gridded one at a time, measurements keep only
  their weighted visibilities, polarisations with the same rows and weights share one gridder plan,
  and the clean keeps fewer image copies (the dirty images wait in a `<name>-dirty-<n>.spill` file
  until they are written). On E2-B's J1833−2103 (IQUV, 8 joined channels, 2048², masked) the peak fell from 20.2 to
  9.2 GiB. `-memory-report` now works on Windows, and the polarisation
  path's `-report.json` has the `memory` section.
- Changed (E2-B P1, `research/e2b-misses.md` 9.15-9.16): `frame='casa'` parallactic angles now follow
  casacore (IAU 1976/1980 apparent place, `gst94`, casacore's diurnal shift and polar motion in HADEC) and
  match casacore's own angle to 1.3e-8 rad, against 7e-6 rad before. Calibrate and apply angles shift by up
  to about 7e-6 rad, so archived `RANG_CORRECTED_DATA` no longer matches a rerun bit for bit. The old form
  is kept as `cal_pol.parallactic_angle_tete`.
- New (E2-B fix 5, `research/e2b-misses.md` 9.21-9.22): `gemclean -auto-mask` / `-abs-auto-mask` with
  `-join-polarizations` (and `image.auto_mask` with `image.join_polarizations`), as WSClean 3.7's
  radler: the noise and the peaks are those of the joined I + Q + U + V residual, and the mask is
  the union of every polarisation's model pixels. Masks on unjoined polarisations and `-fits-mask`
  on several polarisations stay refused.
- New (multi-node stage 1, issue #3, `research/chunk-task-api.md`): the chunk loops of `flag`, the
  `complex` solve and `complex` apply are chunk tasks (`rang.core_tasks`: serialisable `ChunkSpec`s, `run`,
  an ordered reduce through the one MS writer) run by a local process pool. New keys `data.executor`
  (`local`), `data.processes` (default 1: in this process, as before) and `data.threads` (the rayon
  threads the processes share); each process plans its chunks under `memory_limit_gb / processes`.
  None of them enters the stage hash. Chain terms, models, CASA-table applies and imaging stay in one
  process.

## 0.2.0 (2026-11-14)

The owner released 0.2.0 on 2026-11-14. Its finish line
(`research/finish-plan.md` section 1) is met in part, and the parts not met
move to 0.3.0 (`research/roadmap.md`).

### Known limitations

- **Not every stage is within its oracle tolerance.**
  - E2-B is the acceptance run on processed LUNO MeerKAT L-band data against
    CASA 6.7.6.14, WSClean and QuartiCal (`research/e2-acceptance.md` 7.3-7.5).
  - **Met:** run and write-back, the readers (casacore, CASA listobs and
    flagmanager, WSClean, dask-ms), FITS output, gridding (exact on all
    1.1e9 cells), K, KCROSS, Xf, Df, and 3C 286 polarisation parity
    (|Δχ| ≤ 0.055°).
  - **Not met, in the frozen and in the amended arm:**
    - Gpol: median 0.124° in the amended arm, against a 0.1° limit.
    - The fcal and gcal K G B composites: median 1.1e-3.
    - CASA applycal on rang's tables: 40 cells over, max 25 eps; flags exact.
    - Image gate 3c.
    - Polarisation angle on 1830−211: |Δχ| up to 13°.
    - Transfer χ (polarisation angle carried from calibrator to target).
    - Rang's leakage: 0.30 %.
  - The diagnosis (`research/e2b-misses.md`, from code and archived numbers;
    no new runs) confirms no rang bug among the seven. Its likely causes:
    - CASA's oracle solved on different flags and weights (composites);
    - the estimators weight data differently (Gpol);
    - float32 rounding in CASA's long apply chain (applycal);
    - a scorer error and unmasked cleaning (3c);
    - χ at p of 0.02-0.06 % (1830−211);
    - LUNO's receptor angle and ionospheric RM (transfer χ).
  - Pre-registered arms A1-A5 test these in v0.3.0.
- **The measurements still to come are now v0.3.0 work:**
  - the E2-A run on ESO 137;
  - E3, the comparison with CARACal's MeerKAT strategy (image quality, flux,
    wall time and memory);
  - the E5 review.
- **Native MeerKAT data is not tested.** The acceptance data is processed LUNO
  data plus simulation (issue #7).
- **No absolute χ claim.** LUNO's χ offset is not explained; see
  `research/chi-offset.md`.
- `flagdata` mode `tfcrop` is refused, and the trained flagger is not shipped.

### Changes since 0.1.0


- Fixed (2026-11-14): a `tools/heavy_lock.py run` or `tools/check_all.py` started inside a heavy-lock
  hold (`RANG_HEAVY_LOCK_HELD`, set by `heavy_lock.py run` for its child) runs inside that hold
  instead of queueing again. A check wrapped in `heavy_lock.py run` held 4 slots idle for five hours
  while its own inner ticket waited, and would deadlock on a full queue. A nested request for more
  than the hold warns and still runs.
- New (2026-11-14): `tools/heavy_lock.py status` prints each hold's real CPU use (its process tree,
  sampled for 2 s) next to its booked slots, marks a hold IDLE under 5 % of one core per booked slot,
  and ends with `booked N slots, using ~M cores`. Report only; nothing is stopped.

- Fixed (correctness audit, `research/correctness-audit-2026-11-13.md`): bad input now fails clearly
  instead of running wrong. A NaN visibility made every gain, bandpass, delay or Df solution NaN with
  its flag clear; non-finite data, model and weight cells are now flagged, which gives exactly the
  solution of the same cells flagged (gain, bandpass, delay, KCROSS, Xf, Df). `core_grid.invert(gridder="wgrid")` with a GPU device raises instead of
  running on the CPU. gemclean's FITS reader (`-predict` models, `-fits-mask`) no longer panics on a
  non-ASCII header byte. `-threshold`, `-abs-threshold` and `-auto-threshold` must be finite and not
  negative. The gain and bandpass solvers refuse zero rows and per-row arrays of the wrong length; delay refuses zero rows.
  Write-back refuses out-of-range DATA_DESCRIPTION ids (a negative one picked the last row). Flag-version
  names with `\ : * ? " < > |` are refused on every platform. `fluxstd.manual` refuses non-positive
  frequencies. No default's numbers change.

- Changed (task df-flag-rule, `research/p-flag-spread.md`): with `apply.parang`, P now flags as CASA's
  `applycal(parang=True)` does on linear feeds: a cell with any correlation flagged after the tables
  (input flags, a bad receptor, a Df-flagged cross hand) is flagged in all four, since P rotates XX and
  YY out of all four correlations. New key `apply.parang_flags` (`spread`, the default; `none`, the
  previous flags) and `parang_flags=` on `rang.applycal.applycal` and `rang.cal_pol.apply`. Values are
  unchanged; without `parang` nothing changes.

- Fixed (E5 final E5-02): `gemclean -model-column DATA`, or a model column equal to the column being
  imaged (`-data-column`, or CORRECTED_DATA when the MS has it), overwrote that column after imaging;
  both are refused with exit 2 before anything is read. `-no-update-model-required` still writes nothing.
- Changed (E5 final F-05): the licence page and `THIRD-PARTY-NOTICES.txt` list CASA's C++ sources that
  the calibration and flag-extension ports follow (GPL-2.0-or-later, LGPL-2.0/2.1-or-later), with
  their copyright notices; each derived file names CASA.
- Changed (E5 final F-01): astropy is a required dependency. Every polarisation solve and `apply.parang`
  take the parallactic angle from it, and a bare `pip install rang-core` stopped there with
  `ModuleNotFoundError`; the `imaging` extra is kept and now adds nothing.
- New: a known-limits page (`docs/limits.md`, linked from the README): scope, flagging, calibration,
  self-calibration, imaging and platform limits with the reports behind them; the E2 and E3 results
  are added when they land (E5 final, `research/e5-final.md`).
- Changed (finish-plan item 27, f11fdd1): an unset `calibrate.refant` (it was refused) means CARACal's
  `auto` choice, or antenna 0 when no antenna qualifies; the default selfcal reference antenna is the
  same choice (it was antenna 0), and `selfcal.refant: auto` runs; the `image.niter` default is
  1,000,000 (it was 100,000).
- Changed: Measurement Set reads take a channel slice in the reader (`core/src/ms.rs`), 2.1-2.2x
  faster on the channel-chunked polarisation solves and bit-identical on 19 frozen comparisons
  (`research/sliced-read.md`).
- Changed (E5 pre-review "Later" findings, `research/e5-prereview.md` section 2.3): `image.fits_mask`
  and a selfcal FITS `cleanmask_method` are read relative to the configuration file, as `flag.strategy`
  and `calibrate.model.lsm`; **deprecated:** a mask found only relative to the working directory is still
  used, with a warning, and a mask found in neither place is refused before anything runs (E5-41).
  Repeated YAML keys are refused with their line numbers (PyYAML kept the last one). Unknown commands and
  options exit 2 on stderr (was 1); `--version` works after other global options; `run --force STAGE` of a
  stage outside `run.stages` is refused; the complex-term refusals and unknown term keys say what to change
  (E5-40). Data whose OBSERVATION `TELESCOPE_NAME` is not MeerKAT run with a warning, and `state.json`
  records `telescope` (E5-39). A flag version left unlisted by a kill is listed by the next save of the same
  flags; a flag version the last attempt recorded but the MS no longer has is warned about
  (`restore_missing`) (E5-42). Every source file carries an SPDX `GPL-3.0-or-later` line (E5-45).

- New: `calibrate.average_time` (default false; task E2, `research/e2-average-time.md`). With it on,
  the K, G, B, F, Gpol, KCROSS, Xf and Df solves use CASA's estimator for long intervals: data and
  model averaged in time within each solution interval (weighted means over unflagged cells after the
  pre-applied tables and P, weight the sum, per baseline, channel and correlation), streamed in blocks
  of rows, and the memory plan counts the averaged rows. E2's whole-scan solves on 4096-channel
  MeerKAT data (176 GiB per interval unaveraged) then fit `data.memory_limit_gb: 8`. Off, every
  solve and the stage hash are unchanged. Refused with a `complex` term.
- New: `selfcal.average_time` (default false; task E2): Sp and Sa solve on data and model averaged
  in time within each solution interval, as `calibrate.average_time` does, so CARACal's solint 120 fits
  8 GiB at 4,096 channels (333 GiB per interval without). Not CubiCal's estimator, which solves every
  sample (owner item 33(3)). Off, the stage hash is unchanged. Refused with Sd.
- New: `calibrate.average_freq` (default false; task E2, the pre-registered "E2-B amended" arm,
  `research/e2-average-freq.md`): the G, F and Gpol solves average their data and model over the
  window's channels before solving (weighted means per row and correlation after the pre-applies and
  P), as CASA's G-type solves do; K, B, KCROSS, Xf and Df are unchanged. Off, every solve and the
  stage hash are unchanged.

- Changed (owner decisions on the E5 pre-review, `research/e5-prereview.md` section 3): receipts are
  `rang.receipt` version 5; a Measurement Set a command modified is listed by its `listing_sha256` (file
  sizes and mtimes), not a full content hash; the stage summaries hash the flags, gain solutions and images
  written and name the tables and settings behind a written column (E5-20). This holds for every directory
  a command modified, not only the MS. The default `run.stages` is the whole chain, flag, calibrate, apply, image, selfcal (was flag,
  calibrate, image, which imaged uncalibrated DATA) (E5-28). The simms antenna tables `data/*.itrf.txt` are
  recorded in `docs/licence.md` as facts, not code; the sdist carries only `meerkat.itrf.txt`, which GeMClean
  compiles in (E5-11). `docs/licence.md` lists codex-africanus and katdal's test helpers (BSD-3), and as
  behaviour reimplemented with no code copied CARACal's `get_refant`, msutils, CASA's flag extension,
  fluxscale and applycal semantics and casacore's table formats, plus casacore-data's observatory
  positions (E5-33). `rang/data/README.md` records the source and SHA256 of `casacore_observatories.json`
  (E5-34). The sdist leaves out `.claude/` and the checkout tools under `tools/` other than `tools/wheel/`,
  and CONTRIBUTING lists what it carries (E5-37). The `recipes` extra installs stimela 2.1.4 on Python 3.13
  and older only, so `pip install 'rang-core[recipes]'` resolves on 3.14 (E5-38).

- New (task E4, `research/e4-tutorial.md`): the tutorial `notebooks/00-ms-to-image.ipynb`, from a
  Measurement Set to an image with `rang-core run` and `gemclean` on A1 small, with its configuration
  and strategy in `examples/ms-to-image/`; the wheels workflow's job `e2e` runs the same chain on all
  five wheels (`tools/e2e/run.py`); `docs/cli.md` gains `gemclean -h`. `examples/a1_simtruth.py`
  finds the checkout's antenna table when rang-core is installed from a wheel.

- Fixed (E5 pre-review, `research/e5-prereview.md`): after `rang-core run ... --force flag`, a stale later stage
  put back the flags saved before its earlier attempt (the old flag output); later stages now start from the
  flags the rerun stage left, whenever that stage restored or wrote FLAG. Before a rerun restores a stage's
  earlier flags, the flags it replaces are saved as the flag version `rang_rerun_<UTC time>`, so flags set
  outside rang are never lost (one more version per rerun). DATA is never written: `apply.column: DATA` and
  `selfcal.model_column: DATA` are configuration errors, selfcal refuses to copy apply's output into an
  `input_column: DATA`, and `rang.core_writeback.WriteBack` refuses DATA. The run directory is locked on
  Windows too, so a second `rang-core` command on the same MS is refused. Malformed configuration values give
  the error report (exit 2), not a traceback. The changed-configuration refusal names `--force` forms both
  commands accept. The wheels and sdist carry `THIRD-PARTY-NOTICES.txt` (QuartiCal's MIT, codex-africanus's
  and Tricolour's BSD-3 notices). The release job publishes to PyPI only after its own checks pass. The MS
  table lock holds on Linux only, as the docs now say.

- Research (task F3, `research/f3-flagger.md`): a second learned RFI flagger, not wired into
  `rang-core flag`. New `rang.f3flag` (wrapper W3, features reference, injections, labels, measures),
  `rang.f3net` (the JAX network for training), the Rust kernel `rang_core::f3flag` with
  `rang._core.f3flag_features` and `f3flag_logits`, the AOFlagger driver
  `tools/oracles/aoflagger/f3_aoflag.py` and `examples/f3_*.py`. `rang.f2flag_sim` gains the
  held-out observation `f3sim-t` (seeds registered in `rang.simtruth.SEEDS`).

- New: `gemclean` is in the wheel (task G8, `research/g8-wheel.md`): the console script `gemclean`
  (and `python -m rang.gemclean`) runs GeMClean's command line inside the extension
  (`rang._core.gemclean_main`); no second binary ships. The command line moved from
  `core/src/bin/gemclean.rs` into `rang_core::gemclean::cli`, which the source build's binary now
  wraps; files, output and exit codes are the binary's (0, 2 on an error, 101 on a panic), and
  Ctrl-C ends the run at once. New `-version` (also `--version`). On 64-bit Linux the extension
  uses gemclean's huge-page allocator, so `-memory-report` works from the wheel.
- Changed: `rang-core`'s `image.gemclean: auto` runs the installed extension's gemclean
  (`python -m rang.gemclean` of the running interpreter) and records the sha256 of `rang._core`;
  the search of PATH and of the checkout's `core/target` is gone. A source build is used only when
  `image.gemclean` names it.

- Changed: `gemclean` grids at `-wgridder-accuracy 1e-4` in single precision by default (task G7,
  `research/g7-defaults.md`): on the 512-channel ESO 137 pilot 33 % less wall at `-j 16`, 27 % at
  `-j 1` and 4.1 GB less memory, within the class B bounds written first. Single precision is the
  default for an accuracy of 1e-5 or coarser; the new `-double` forces double precision, and
  `-wgridder-accuracy 1e-6` alone gives the earlier form. `rang-core`'s `image.wgridder_accuracy`
  defaults to 1e-4, the model column follows gemclean's precision, and the image and selfcal stage
  hashes change once (`--force`).
- Fixed: `gemclean`'s restoring beam is fitted as WSClean 3.7's binary fits it (a unit-peak Gaussian
  in linear space over a box of 10 theoretic beams, regrown up to five times, on the box's quadrant
  that schaapcommon's unsigned offsets leave in; the start is the theoretic beam, raised to the
  Gaussian taper). BMAJ and BMIN agree with WSClean's to 4.3e-7 on 19 cases; before, BMAJ was 9-30 %
  narrower. Every restored image and every FITS header's `BMAJ`, `BMIN`, `BPA` change; dirty, PSF,
  model and residual data do not. The report's `main_lobe_pixels` is now `fit_pixels`.

- New: per-image clean masks and cut-offs in `rang-core selfcal` (`research/c5b-selfcal-masks.md`),
  CARACal's `clean_cutoff`, `cleanmask_method` and `cleanmask_thr` as `selfcal.clean_cutoff`,
  `selfcal.cleanmask_method` (`wsclean`, `none` or a FITS mask path) and `selfcal.cleanmask_thr`:
  lists over images 1 to `rounds + 1`, the last entry repeating, passed to gemclean as
  `-auto-threshold`, `-auto-mask` and `-fits-mask`. Empty by default (images as before); `sofia`,
  `breizorro` and local-rms masks are refused. The selfcal summary records each image's
  components, major cycles and stop reason. The new keys change the selfcal stage hash once
  (`--force`). Measured on C5's truths: CARACal's masks do not meet C5's T2 gate (held-out cases
  included) and do not lift C5's model-absorption limit; archive
  `research/results/c5b-selfcal-masks.json`.
- Research: E1, the whole chain on A1's simulated truth (`research/e1-chain.md`): `rang-core run`
  (flag, CARACal's full-Stokes calibrate, apply, selfcal, image) on A1 full's first 32 integrations
  per scan exits 0; no E1 gate of A0 is met as frozen and no rang bug was located (the K failures are
  CASA's own on the same flags). Scripts in `research/results/e1-chain-scripts/`, archive
  `research/results/e1-chain.json`. No package code changed.
- New: GeMClean masks, tapers and uv limits (`research/g4-masks.md`), WSClean 3.7's options:
  `-fits-mask` (one plane, the image's size); radler's automatic mask `-auto-mask`,
  `-abs-auto-mask`, `-auto-mask-nmiter` in the default `dual` mode (Högbom, joined channels and
  multiscale with its per-scale masks; needs `-mgain` or `-minor-to-threshold`);
  `-taper-gaussian` (arcseconds by default), `-taper-tukey`, `-taper-inner-tukey`, `-taper-edge`,
  `-taper-edge-tukey`, `-minuv-l` and `-maxuv-l` on the weight grid's cells, and `-minuvw-m`,
  `-maxuvw-m` on rows. `rang-core image` passes `auto_mask`, `abs_auto_mask`,
  `auto_mask_nmiter`, `fits_mask`, `taper_gaussian`, `taper_tukey`, `taper_inner_tukey`,
  `minuv_l`, `maxuv_l`, `minuvw_m`, `maxuvw_m`; `image.uvrange` stays refused (use those keys),
  and `auto_mask` without `mgain` is a configuration refusal. `-local-rms`, `-casa-mask`,
  `-horizon-mask` and `-clean-border` are refused.
- Fixed: `image.gemclean: auto` finds `core/target/<profile>/gemclean.exe` on Windows. The test
  stand-in for gemclean is a Python script (a `.cmd` wrapper on Windows), and the selfcal refusal
  test no longer needs a built binary. `examples/a1_simtruth.py` uses spawned workers where fork is
  missing (Windows); fork elsewhere, unchanged. New `tools/heavy_lock.py`, one heavy job at a time across
  Windows and WSL; CONTRIBUTING describes native Windows development.
- New: `gemclean -pol` and `-join-polarizations` (`research/g9-stokes.md`): Stokes I, Q, U, V and
  XX, YY in any combination, parsed as WSClean 3.7 parses `-pol` (`IQUV`, `iquv`, `xx,yy`), formed
  from linear-feed correlations with WSClean's arithmetic and weights (`min(4 w_a, 4 w_b)` for a
  formed Stokes parameter); WSClean's file names (`<name>[-0000]-<pol>-<kind>.fits`, one PSF per
  channel from the first polarisation), `CRVAL4`, imaging-weight sources and header weights; joined
  polarisations pick peaks on the normalised linear sum, as WSClean 3.7's default loop does (its
  help text says the sum of squares; recorded in the note), so with QU joined, components whose
  Q and U cancel are not cleaned, in GeMClean as in WSClean 3.7 (IQUV joining, as E2-B's, is far
  less exposed); both work with `-channels-out` and
  `-join-channels`. XY, YX, circular correlations and `-link-polarizations` are refused.
  `rang-core image` passes `image.pol` and `image.join_polarizations` (only when not the defaults),
  so E2-B's image section is no longer refused. Single-polarisation I imaging is unchanged.
- New: `gemclean -multiscale` (`research/g5-multiscale.md`): WSClean 3.7's multiscale CLEAN,
  radler's algorithm with its sub-minor loop (`rang_core::gemclean::multiscale`), with
  `-multiscale-scales`, `-multiscale-max-scales`, `-multiscale-scale-bias`, `-multiscale-shape`
  (tapered quadratic or Gaussian) and `-multiscale-gain`; scales from WSClean's theoretic beam;
  the residual made exact for the image-domain beam after every sub-minor loop. Works with one
  output channel, joined channels (with `-fit-spectral-pol`) and unjoined ones, and with
  `-auto-threshold`. `rang-core image` passes `multiscale` and the new keys `multiscale_scales`,
  `multiscale_max_scales`, `multiscale_scale_bias`, `multiscale_shape` and `multiscale_gain`.
  Without `-multiscale` the images are byte-identical to before.
- New: `rang-core selfcal` (and `run` with `selfcal` in its stages) runs CARACal's self-calibration
  rounds (`research/c5-selfcal.md`): `selfcal.rounds` rounds of a gemclean image (the input column
  first, the output column after), its model images predicted into `selfcal.model_column`
  (`rang.core_model.write_model_data`), one term solved on `selfcal.input_column` against it and
  applied into `selfcal.output_column`, then a final image. One term per round, the last repeating
  (CARACal's `gain_matrix_type`): `Sp` (phase, QuartiCal `phase`), `Sa` (amplitude and phase,
  `diag_complex`) and `Sd` (CARACal's `Fslope`, QuartiCal `delay_and_offset`, started at zero
  delay); default phase then amplitude. An integer `solint` is N integrations from each scan start
  (CARACal's timeslots), `Ns` CASA's seconds bins; `freqint` N channels for Sp and Sa. Solves are
  chunked within `data.memory_limit_gb`; `selfcal.gain_clip` flags solutions, `selfcal.minuvw_m`
  drops short baselines, new key `selfcal.refant`. `CORRECTED_1GC` is copied from `apply.column`
  after this run's apply. Solutions go to a QuartiCal gain store per round. New module
  `rang.cal_selfcal`; `rang.cal_gain`'s chunked solve takes channel chunks. `complex`
  self-calibration terms are refused (`refant: auto` in selfcal was refused too, until item 27).
- New: `rang-core calibrate` runs the K, G, B, A and F terms and the polarisation terms Gpol,
  KCROSS, Xf and Df within `data.memory_limit_gb` (`research/w3b-chainchunks.md`): each solve reads
  its field in chunks of whole solution intervals (B, Xf and Df also in channels of one interval),
  pre-applied on whole rows, with the result of the one-call solve bit for bit. The stop test of the
  G, B and K kernels is replayed over the chunks from new counted kernels (`rang._core.cal_gain_trace`,
  `cal_delay_trace`, `cal_delay_offset_trace`; Rust `diag::solve_counted`, `delay::solve_counted`,
  `delay_offset::solve_counted`), Df's gauge test is found exactly over the chunks, and the A step's
  Tricolour pass flags in blocks of baselines on each group's time grid. `preflight` no longer refuses
  these terms above the limit; it refuses only a solution interval (B, Xf, Df: one channel of one)
  that does not fit, naming the GiB. The library functions take a `budget` (default: one chunk, as
  before). P's angles come from a table per unique time and antenna (`rang.cal_pol.angle_table`,
  `table_angles`), so `applycal(parang=True)` and the polarisation solves hold no per-row angle array.
  New module `rang.cal_chunks`. The `extendflags` step (`rang.flag_extend.extend_ms`) splits a 60 s chunk
  larger than its batch into blocks of whole baselines, with the same flags.
- New: `refant: auto` and `calibrate.polcal.extendflags: true` run in `rang-core calibrate`
  (`research/e0-refant-extend.md`). `auto` is CARACal's `get_refant` (`rang.cal_refant`): the
  first three antennas **by name** within `calibrate.refant_maxdist` (1000 m) of the array centre
  whose every baseline is at least `calibrate.refant_minbase` (150 m); flags play no part, as in
  CARACal's code (its comment says fewest flags). It is chosen once before anything is written, and
  the stage stops when no antenna qualifies. `extendflags` is CASA's `flagdata(mode='extend')`
  with CARACal's settings (`ntime='60s'`, `combinescans`, `growtime` and `growfreq` 80,
  `growaround`, `flagneartime`, `flagnearfreq`, `extendpols`; `rang.flag_extend`, Rust kernel
  `core/src/flag_extend.rs`), run before the polcal solves on the Gpol, KCROSS and Xf fields and then
  the Df fields, within `data.scans`. The two new keys change the calibrate stage hash, so a
  calibrate stage finished earlier reruns once with `--force`.
- New (research, task F2, `research/f2-flagger.md`): `rang.f2flag`, a 2,785-weight per-baseline
  convolutional RFI flagger (features and network in NumPy/JAX, training in JAX on CPU), its Rust
  inference kernel `rang_core::cnnflag` (`rang._core.cnnflag_logits`, rows in, logits out, parity with
  JAX tested), and `rang.f2flag_sim`, simulated MeerKAT L-band scans on LUNO's window with RFI of known
  mask from `rang.simtruth` (F2's seeds registered in `simtruth.SEEDS`). Not wired into `rang-core
  flag`; weights are run outputs, not shipped.
- New: `gemclean` writes the model column after imaging, as WSClean 3.7 does (`-update-model-required`,
  the default; `-no-update-model-required` leaves the MS unwritten), and has WSClean's `-predict` mode
  and `-model-column` (`research/g6-predict.md`). The model images (`<name>-model.fits` or
  `<name>-000k-model.fits`, gemclean's or WSClean's) are predicted with the gridder at the MS's own
  channels into every selected row (field, data description 0, cross-correlations; flags play no part):
  XX = YY = I, XY = YX = 0. An added column is TiledShapeStMan and starts at zero, as WSClean's does.
  `rang-core image` with `image.write_model: true` writes MODEL_DATA through W1's write-back with the
  same predictor (`rang.core_model`, `rang._core.gemclean_predict`), and always runs gemclean with
  `-no-update-model-required`. The scripts in `examples/` that image shared data now pass
  `-no-update-model-required`.
- New: `gemclean -scans <list>` and `-unit-weights` (rang's own options). gemclean now falls back to WEIGHT
  as WSClean does: WEIGHT_SPECTRUM is read only when row 0 holds a cell of the data's shape
  (`research/w6-imaging-inputs.md`). `rang-core image` passes `data.scans` and `data.weights: uniform`
  to these options. It no longer refuses either of them, nor a declared WEIGHT_SPECTRUM with unwritten
  cells, and it writes nothing into the MS for uniform weights. An imaged field with no rows in
  `data.scans` is refused.

- New: the Stimela2 recipe `recipes/rang-chain.yaml` runs `rang-core flag`, `calibrate`, `apply`
  and `image` in order on one configuration and MS, with the cabs `rang-flag`, `rang-calibrate`,
  `rang-apply` and `rang-image` in `recipes/rang-cabs.yaml`; each cab runs the console script
  (`research/w5-stimela.md`). The recipes `recipes/core-*.yaml` are unchanged in their steps and
  now start with `# rang-recipe: research`: they replay frozen campaigns. `tests/test_w5_recipes.py`
  checks the marker on every recipe and the cabs' arguments against the commands.
- New: `rang-core calibrate` runs the polcal section's Gpol, KCROSS, Xf and Df (CARACal's strategy 1,
  `rang.cal_pol`; `research/c6w-polwire.md`) after the primary and secondary terms, and `rang-core
  apply` corrects by the parallactic angle with `apply.parang: true` (after the tables, as CASA's
  `parang=True`; `rang.applycal.applycal(parang=True)`, angles per field independent of the
  chunking). New keys: `calibrate.polcal.model` (`nrao`: CARACal's `nrao_xcal.yml` 3C286 or 3C138
  written to MODEL_DATA on the polcal fields; `column`), `calibrate.polcal.frame` (`casa` default),
  KCROSS `estimator` (`casa` default, `refined`), Df `min_data_fraction` (off by default; CASA has
  no such rule). Df's table is clipped at CARACal's 0.6 by default. `feed_angle_rotation` now sets
  the receptor angle used for P, in memory (CARACal sets it in FEED); FEED is not rewritten. Applying
  polarisation tables without `apply.parang`, `preavg`, Gpol `calmode: ap` and `extendflags: true`
  (not ported, no owner) are configuration errors; nothing is refused for C6a, C6b or C6c any more.
  The defaults of C6's open decisions are provisional.
- New: `rang.cal_pol`, the polarisation terms in CARACal's order (`research/c6-polterms.md`): `gpol`
  (phase-only G with the parallactic angle), `kcross` (CASA's cross-hand delay FFT), `xf` (CASA's
  cross-hand phase), `df` (the linearised leakage by least squares with CASA's subtractive reference),
  `clip_df`, `parallactic_angles`/`row_angles` (CASA's frame by default, provisionally; `frame='rang'`
  keeps the geodetic one), `rotate` and `apply` (tables, then P). Rust kernels
  `core/src/cal/parang.rs`, `crosshand.rs`, `leakage.rs`; `cal/apply.rs` and `formats/caltable.py`
  now apply `Kcross Jones` and `Xf Jones` tables. Wired into `rang-core calibrate` and `apply` by
  task C6w (the entry above).
  `rang.simtruth` gains the versions `poldx` and `polholdout` (CASA's parallactic frame, a leaking
  reference antenna); the other versions are unchanged.
- New: `rang-core calibrate` runs CARACal's cross-calibration terms K, G, B, A and F in C1's order
  (`research/c2e-calibrate.md`). The config's `calibrate.primary` and `calibrate.secondary` terms
  go to `rang.cal_chain.run`: K (`delay_and_offset`), G and B with their listed tables pre-applied,
  written as CASA tables in the run directory; F appends a G solved on the secondary against a
  unit point model to a copy of the primary's last G, then `fluxscale`, and the fitted flux densities
  go into the summary; A applies the section's last table of each type to its fields
  (CORRECTED_DATA, `calflag`) and runs the Tricolour port on the corrected data, OR-ing its flags
  into FLAG (CARACal runs tfcrop there). `rang-core apply` applies these tables through
  `rang.applycal` with each target's `interp` and `gainfield`. calibrate now saves and restores a
  flag version like the other writing stages. A K table applied without a G or F is reported:
  its phase offsets are left for G. Refusals no longer name C2a to C2d; what the `complex` term
  never takes is a configuration error pointing to the K, G and B terms. `refant: auto`,
  `solnorm: true` and `calmode: a` are refused as not ported.
- Changed: `rang.cal_gain.gaincal`, `rang.cal_delay.gaincal`, `rang.cal_bandpass.bandpass` and
  `rang.applycal.applycal` take `scan` (a list of SCAN_NUMBERs); the solves take
  `weight_column=None` for unit weights and read a WEIGHT column per channel. Defaults are
  unchanged. `rang.simtruth` has a held-out version `holdout128` (new seeds).
- Added: polarised calibrator models (task C7a, `research/c7a-polmodels.md`).
  `rang.calmodels.Manual` takes CASA `setjy(standard='manual')`'s full form, `fluxdensity=[I, Q,
  U, V]`, `polindex`, `polangle` and `rotmeas` (referenced to `reffreq`, as CASA), following
  CASA's tabular and spectral-index paths, and writes all four correlations in the sky frame
  (`XX = I+Q`, `XY = U+iV`, `YX = U-iV`, `YY = I-Q`; no parallactic angle, as `setjy`).
  With one `spix` term it copies CASA's TOPO-to-LSRK conversion of channel 0
  (`calmodels.lsrk_over_topo`, astropy; recorded in the receipt), within 1.5e-7 of CASA.
  `calmodels.NRAO_XCAL` and `caracal_xcal()` hold CARACal's 3C286 and 3C138 models.
  `rang-core calibrate` accepts `calibrate.model.flux_jy` with Q, U, V and the polarisation
  keys for `source: manual`; `polindex` without `polangle` (or the reverse) and the polarisation
  keys with another source are refused. Polarised sky-model components stay refused.
- New: `rang-core flag`, `calibrate` and `apply` run within `data.memory_limit_gb` (default 8 GiB of
  resident memory) by chunking by time and row (`rang.core_chunks`, `research/w3-chunking.md`):
  the flagger takes blocks of baselines of a field and scan on the group's whole time grid
  (`core_flag.flag_rows(time_grid=...)`), the `complex` solve takes chunks of whole solution
  intervals (time bins, or frequency bins of one time bin) and replays the solver's global stop
  test over them, so gains equal the one-call solve bit for bit, and apply and the models use row
  chunks of the limit. Results do not depend on the limit or on `data.chunk_rows` (now a cap on
  the rows of every chunk), so neither enters a stage's configuration hash. A limit too small for
  the process, one baseline of a scan or one solution interval is refused before anything is
  written, naming the GiB needed. No visibility column is read whole by the three stages;
  `cal_gain` and `cal_delay` read only the rows of the field they solve. The K, G, B, A and F
  terms are not chunked yet: a field they would read beyond the limit is refused, naming the GiB
  needed.
- New: A1's generator has a `w3` version (64 antennas, 4096 channels) and `--chunk-ints`.

- Changed: `rang-core flag`, `calibrate`, `apply`, `image` and `config check CONFIG MS` check the
  Measurement Set per stage before anything is written and report every problem at once, each
  naming its reason (`research/w4-unsupported.md`). Refused: several data descriptions in use
  (split one spectral window out first), circular, single or reordered correlations, two
  correlations for `calibrate` and `apply` (the complex term needs four), no FLAG or FLAG_ROW,
  no weights for `calibrate` (unless `data.weights: uniform`) or `image`, a FIELD_ID without a
  FIELD row, a named field or a `data.scans` selection with no rows, a FIELD name of several
  fields in `image.fields`, and `image` when `data.scans` leaves out a scan of an imaged field
  (gemclean has no scan selection), on a data description other than 0 or with a
  WEIGHT_SPECTRUM column whose cells were never written. Two linear correlations (XX, YY)
  are now flagged and imaged. Autocorrelations are flagged and corrected but left out of the
  `complex` solve; `calibrate` reads WEIGHT when row 0 of WEIGHT_SPECTRUM has no cell of the
  DATA shape, and `image` refuses such an MS because gemclean would stop on it.
  `data.weights: uniform` for imaging is still refused, now naming W4 (an owner decision).
- New: `rang.cal_fluxscale`, the flux-scale term F (`research/c2d-fluxscale.md`). `fluxscale(caltable,
  reference=..., transfer=...)` is CASA's `fluxscale` on a G table, with its statistics in the Rust
  core (`core/src/cal/fluxscale.rs`): per-antenna mean amplitudes, the median ratio to the reference
  (casacore's median rule), `fd = ratio²` and CASA's error, `gainthreshold`, several reference
  fields, `refspwmap`, and the weighted spectral fit across windows (`fitorder`); it returns the
  flux-scaled table and a record shaped as CASA's. `bootstrap(ms, primary, secondary)` runs
  CARACal's F step: G on the secondaries against a unit point model (`smodel_array`), appended to a
  copy of the primary's table (`append`), then `fluxscale`. Selections by antenna, time or scan and
  `incremental=True` are refused. Measured against CASA 6.7.6 `fluxscale`: the same flux densities,
  errors and F tables as CASA on CASA's own G tables (fit errors at `fitorder=2` within 2.6e-5), and
  within 4e-4 end to end.
- Changed: `rang.cal_gain.gaincal` takes `spw` to solve one window of a multi-window MS (tables are
  pre-applied on single-window data only).
- Changed: `examples/a1_simtruth.py generate` takes `--seeds` and `--gcal-flux`, `--gcal-spix`,
  `--gcal-reffreq` (the default versions are unchanged).

- New: `gemclean -channels-out N`, `-join-channels`, `-fit-spectral-pol N`, `-channel-range S E`,
  `-mf-weighting`/`-no-mf-weighting` and rang's own `-average-channels N`, as WSClean 3.7 has
  them: output channels grouped as WSClean groups them, MF weighting by default with joined
  channels, a joined minor loop that picks on the weighted sum of the channel residuals and puts a
  component in every channel (GeMClean's exact value per channel, then WSClean's ordinary polynomial
  fit in `nu/nu_ref - 1`), and per-channel `<name>-0000-<kind>.fits` and weighted
  `<name>-MFS-<kind>.fits` images. `-fit-spectral-log-pol`, `-deconvolution-channels` and squared
  joining are refused. One output channel is byte-identical to before. `rang-core image` passes
  `channels_out`, `join_channels`, `fit_spectral_pol` and `average_channels` to gemclean instead
  of refusing them (`research/g3-spectral.md`).
- New: `rang.applycal.applycal(ms, gaintable, interp, gainfield, calwt, field)`, CASA's
  `applycal` on a Measurement Set: row chunks through `rang.core_writeback` (a flag version first),
  the Rust kernel per field and data description, CORRECTED_DATA (added as `clearcal` does when
  absent), FLAG OR'd, and with `calwt` on a G, T or B table WEIGHT and WEIGHT_SPECTRUM reset from
  SIGMA and scaled as CASA does (K, Df and general Jones terms leave weights alone). Field maps
  `''`, a field name and `nearest` as CASA's. Measured against CASA 6.7.6 `applycal`
  (`research/c4b-apply-ms.md`).
- Changed: the apply kernel (`rang.cal_apply`) writes cells under a one-sided diagonal solution flag
  as CASA does (the good side still applied), tracks phases over the two slots it interpolates
  between, and uses casacore's linear-interpolation formula; new `cal_apply.apply_jones` applies
  a general 2×2 term on its own solution bins.
- New: `rang-core apply` applies the `complex` terms of `rang-core calibrate` to the fields they were
  solved on, into CORRECTED_DATA; `rang-core calibrate` writes `setjy`, `manual` and `lsm` models to
  MODEL_DATA through `rang.calmodels` and solves against them. Applying a complex term to another
  field and polarised models are refused, naming C2a and C7a.

- Changed: `rang.cal_delay` solves K as QuartiCal 0.2.7's `delay_and_offset` by default (a delay
  and a free phase per antenna and hand, `core/src/cal/delay_offset.rs`), with rang's offset start
  (the FFT peak's phase, `offset_start=True`; `False` is QuartiCal's estimator exactly) and a delay
  error with the offset marginalised; `kind="delay"` keeps C2b's term. It meets CASA's
  `gaincal(gaintype='K')` with nothing pre-applied, as CARACal solves K. The `K Jones` table holds
  the delays only; the offsets are in `DelaySolution.offsets` and G absorbs them
  (`research/c2c-bandpass.md`).
- New: `rang.cal_bandpass`, the bandpass B: `diag_complex` per channel in Rust with CASA's rules per
  channel (`minblperant`, `minsnr`, the reference antenna) and CASA's `fillgaps`
  (`core/src/cal/bandpass.rs`), `bandpass(ms, ...)` as CASA's `bandpass(bandtype='B')` (defaults
  `combine='scan'`, `fillgaps=0`), writing CASA `B Jones` tables. `rang.cal_chain.primary` solves
  the primary calibrator's K, G, B in CARACal's order, each with the earlier tables applied.
  `rang.simtruth` has a `holdout256` version (new seeds, 256 channels) (`research/c2c-bandpass.md`).
- New: `rang.cal_delay`, the delay term K in Rust (`core/src/cal/delay.rs`): QuartiCal 0.2.7's
  `delay` kernel with its FFT initial estimate (FFT, then Gauss-Newton over all baselines).
  `solve(...)` on arrays; `gaincal(ms, ...)` as CASA's `gaincal(gaintype='K')`, with CASA's
  solution intervals, pre-applied tables through `rang.cal_apply` (SIGMA weights then, as
  `rang.cal_gain`) and CASA's K referencing (to the first refant, no flex or strict, no `minsnr`
  or `minblperant`, which CASA's K does not apply); `to_caltable` writes a CASA `K Jones` table
  (float32 delays in ns, the one-channel window at the band centre), which `rang.cal_apply`
  applies. It matches CASA only with a G pre-applied; without one, antenna phases bias it
  (`research/c2b-delay.md` section 6; the K model is an owner decision). `rang.simtruth` has a
  `delay50` version (delays of 1-50 ns, 256 channels) (`research/c2b-delay.md`).
- Changed: `gemclean` needs far less memory, with byte-identical images (task G2,
  `research/g2-memory.md`). It reads the Measurement Set at the exact size with Stokes I in single
  precision, compacts in place, keeps no copy of the gridding weights, holds single-precision
  visibilities as read, forms each residual in the gridder's sorted values instead of a
  visibility-sized buffer, forms the 2n PSF before the plan of the image grid and frees it after
  the beam is built. Peak RSS on the ESO 137-006 pilot at 512 channels went from more than 24 GB
  (about 32 GB estimated) to 19.7 GB; at 256 channels from 18.4 to 12.2 GB; on 2048² simulated
  skies from 3.46 to 2.99 GB.
- New: `gemclean -memory-report` prints the heap held per phase of a run (read, weights, PSF,
  beam, each major cycle) and the main buffers' sizes; `-report.json` carries the same under
  `memory` (`research/g2-memory.md`). Images are unchanged.
- New: `rang.calmodels`, calibrator models written to `MODEL_DATA` as CASA's `setjy` writes them
  (C1 term T0). `set_model(ms, field, spec)` takes a flux-density standard of `rang.fluxstd`, a
  `manual` model (flux density, reference frequency, log10 spectral terms), per-channel Stokes rows
  (`PointStokes`), or a component list such as CARACal's `pks1934-638.lsm`, predicted through
  `core.predict_components`. It writes through `rang.core_writeback` and leaves other fields'
  rows as they are. Polarised `manual` models are refused until C7a (`research/c3a-models.md`).
- New: commands for your own Measurement Set, `rang-core flag`, `calibrate`, `apply`, `image`,
  `selfcal` and `run CONFIG MS`, driven by one YAML configuration (schema `rang-config`, version
  1; `rang-core config defaults` prints every key with its default, `rang-core config check`
  validates). `flag` runs the Tricolour port per field and scan and writes FLAG; `calibrate`
  solves the `complex` term and writes a QuartiCal gain store; `image` runs `gemclean`. The rest
  of CARACal's chain (K, G, B, F, polarisation terms, apply, self-calibration, multi-channel and
  polarised imaging) can be written in the configuration and is refused with the task that adds
  it. A run directory (`<ms>.rang-run`) keeps the state, so `run` skips finished stages and
  resumes at a failed one. Flags are saved as the CASA flag version `rang_original` before the
  first write, and as `rang_<stage>_<time>` before each stage writes (`research/w2-commands.md`).
- Changed: the research stages moved under `rang-core research` (for example `rang-core research
  flags compare`); the old top-level forms now say where they went. PyYAML is a dependency.
- New: `rang.cal_gain`, the gain term G in Rust (`core/src/cal/diag.rs`, `reference.rs`):
  diagonal complex (`calmode='ap'`) and phase-only (`'p'`) solves ported from QuartiCal 0.2.7's
  `diag_complex` and `phase` kernels, with CASA's solution intervals (`solint`, `combine`),
  `uvrange` (metres), `minblperant`, `minsnr` and reference antenna (`flex`, `strict`); earlier
  tables are pre-applied through `rang.cal_apply`, and the result is a CASA `G Jones` table
  (`research/c2a-gain.md`).
- `tools/check-all.sh` has a new last step, `gain-hashes` (`tools/gain_hash_gate.py`): it recomputes
  the archived `complex` gains (`4ed2aa89…`, `7b370c13…`) and core phase 2's LUNO convergence, and
  fails on any change. The archived inputs are found in `$RANG_ARCHIVE_OUTPUTS`, `outputs/` or
  `~/Github/rang/outputs`; `RANG_GAIN_HASHES=optional` skips the step on a host without them.

- New: `rang.core_writeback`, write-back to an existing Measurement Set. `WriteBack` adds
  `MODEL_DATA`, `CORRECTED_DATA` (or any data column) and `WEIGHT_SPECTRUM` as CASA's `clearcal`
  adds them, writes any column, `FLAG` and `FLAG_ROW` in row chunks, saves the original flags as a
  CASA flag version (`rang_original`) before the first write, and refuses to start after an
  interrupted session until the flags are restored (`restore_flags`). `rang.formats.flagversions`
  now saves in chunks, atomically, and gains `restore`. CASA, WSClean, python-casacore and dask-ms
  read the written columns (`research/w1-writeback.md`).
- The core table writer now writes a tiled column's header through a temporary file and a rename,
  so a process killed during a flush cannot leave it truncated. The bytes written are unchanged.

- New: `rang.simtruth` and `examples/a1_simtruth.py`, a simulated MeerKAT L-band observation in
  full polarisation with known truth. It has K, B, G, KCROSS, Xf, linear Df and parallactic
  rotation, a self-calibration residual, RFI with bit masks, and thermal noise of known σ, and is
  written as a Measurement Set through rang's table writer. There are two versions: small (16
  antennas, 64 channels, 41 MB) and full (64 antennas, 256 channels, 35.8 GB). CASA
  `applycal` with tables made from the truth inverts it within class C
  (`research/a1-simtruth.md`).
- New: `rang.cal_apply.apply`, a Rust kernel (`rang._core.cal_apply`) that corrects or corrupts
  visibilities in memory by CASA K, G, T, B and Df tables, with `applycal`'s `linear` and `nearest`
  interpolation in time and frequency and its `calflag` flags, including how Df flags and
  substitutes bad leakages (`research/c4a-apply.md`). KCROSS, Xf and the parallactic angle are
  refused until their steps. Weights are not changed and nothing is written to a Measurement Set yet.
- New: `gemclean -beam-band`, off by default. Resyncs use the beam's spectrum only as far as the
  longest baseline and the w-term reach. Images differ slightly from flag off. Over 12 interleaved
  pairs with coarse gridding (`-single -wgridder-accuracy 1e-4`) it saved 11-16 % of the wall on
  two simulated skies and 4-5 % on a third (`research/gemclean-speed.md`).
- The root crate and binary are now `rang-sim`, `rang.toy_output` is now `rang.sim_output`,
  `RANG_TOY_BIN` and `RANG_TOY_LIB` are now `RANG_SIM_BIN` and `RANG_SIM_LIB`, and
  `examples/toy.py` is now `examples/pointing_sim.py`. No aliases are kept. Output bytes are
  unchanged. Receipts are `rang.receipt` version 4.
- `gemclean` takes w-planes in groups of 4, within 2 GiB of grids. Results are unchanged; peak
  memory rises (2.84 to 3.38 GB on one simulated job). Other callers of the exact gridder stay at
  one plane, because larger groups were measured only on gemclean. `RANG_WGRIDDER_PLANE_GROUP`
  overrides either default.
- New: the reference imager `gemclean` and its binary, and the flagged Gram operator. Their
  speed figures are provisional.
- New: `gemclean -stop-rule certified`, a minor-cycle stop rule with Lean-proved consequences
  (`research/stop-rule-theorem.md`). It costs about three times the default's major cycles and a
  table of about 100 gridder calls, so it is not the default, and the default's images are unchanged.

## 0.1.0 (2026-11-02)

First release. A research demonstrator for MeerKAT calibration and
flagging, not an operational calibrator; no advantage over the state of
the art is claimed.

**The Rust core.** The calibration chain of the gain-TV flagging
experiment runs in one Rust core, reached from Python through the PyO3
extension `rang._core`: fused visibility statistics, a QuartiCal-style
gain solver, the component predictor, blosc decoding of the public zarr
stores with HTTP range reads, the Tricolour strategies and SumThreshold,
WSClean imaging weights, a w-stacking gridder and the exact wgridder, a
read-only Measurement Set reader and a casacore table writer that creates
Measurement Sets and CASA calibration tables byte-identical to casacore
3.8.1 and CASA 6.7.6 (bar uninitialised memory). Every port is checked against its upstream oracle
(QuartiCal, Tricolour, AOFlagger, WSClean, python-casacore, casacure) or
against the archived results of the frozen campaigns.

**Simplification and speed.** The solver, the fused pass, SumThreshold and
the gridder run in parallel; the w-stacking gridder and FFT also run on the
GPU through `wgpu` behind the `gpu` feature. The ctypes backend is gone:
importing `rang` or calling a kernel never runs Cargo, and the extension
releases the GIL around every kernel. One command line, `rang-core STAGE
VERB`, writes a `rang.receipt` per call and a `rang.archive` per run. The
frozen QuartiCal and Stimela campaigns, their containers and modules moved
to `history/`; the package keeps verbatim extracts of what the core uses.
The package was renamed from `rangtoy` to `rang` (distribution
`rang-core`). `rang-core --version` and `rang.__version__` report the
version.

**Wheels and CI.** One abi3 wheel per platform for CPython 3.10 and newer:
Linux x86_64 and aarch64 (manylinux_2_28), macOS arm64 and x86_64, and
Windows x86_64, each tested on CPython 3.10 and 3.14 on its own OS with
Cargo absent, with casacure as a second oracle of the table reader and
writer. A `v*` tag that equals the `pyproject.toml` version attaches the
wheels and the sdist to a GitHub release and publishes them to PyPI by
trusted publishing. The sdist holds only the crates, the Python package
and the tests the wheel runs.

**Documentation.** A Sphinx site (<https://pythonic.nl/rang-core/>)
with installation, concepts, the command line, the API reference and the
research story; five executed tutorial notebooks (data and rank, flagging
step by step, gains and TV, imaging, the flagging experiment) and two
science notebooks (the gain-TV verdict; beam and pointing).

**Science verdicts.** The gain-TV-guided flagging experiment is closed as
null: on LUNO 1934−638 at four stations and across the whole array, on
PKS 1830−211 under a stored and a scalar model, under CARACal's field model
and with a closure-invariant arm, 90 pre-registered calls gave 64 null and
26 undecidable, none better or worse, and the method costs 4.6–5.9× the
baseline. The solver study changed no default (the QuartiCal issue 452
weight fix is opt-in through `RANG_SOLVE_OPTIONS`). For beam and pointing,
the SARAO holography beam is the reference and the SARAO/SKA Gaussian
pointing fit is ported bit-exact; the identifiability survey finds
per-antenna pointing and squint constrainable on the calibrator and ESO137
data, array-common pointing and ellipticity on the ESO137 track, and beam
width nowhere. Pointing self-calibration against those baselines is the
next step. Negative results are kept in `research/`.
This covers a gain-TV-guided threshold policy; a flagger trained on gain TV
is a separate question, not yet tested.

**Provenance and the wheel (wave 4 fixes).** Receipts (`rang.receipt`
version 3) record every result-affecting `RANG_*` variable from one registry
and the package source; the solver takes its options as an argument; `commit`
is null outside a checkout (W4-1). The closure and flux-standard kernels run
in the extension, so no kernel call builds with Cargo and the wheel is
self-contained (W4-3).
