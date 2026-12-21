# snelkat 0.7.0: the changelog entries in full

The Unreleased section of `CHANGELOG.md` as it stood at `d2e6c617` (2026-12-21), unedited, before it was condensed into the
0.7.0 section: 200,000 characters against GitHub's limit of 125,000 for a release body. It holds the file names, tests, archives
and timing details that the released section leaves out. Entries keep the names `rang` and `rang-core`. Not in it, but in the
released section: #578, #580-#583, #585-#587, #589, #591, #523, #600 and the #430 readings, which had no entry.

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
