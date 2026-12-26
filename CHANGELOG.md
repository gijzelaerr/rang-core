# Changelog

All notable changes to snelkat (PyPI `snelkat`, package and command `snel`).
Up to 0.6.0 it was called rang (PyPI and command `rang-core`, package `rang`);
entries for 0.6.0 and earlier keep those names. The version is set once, in `pyproject.toml`; the
three `Cargo.toml`s, the documentation and `snel.__version__` follow it, and
`tests/test_w4_5_release.py` checks that they agree. Pushing the tag `v<version>`
builds, tests and publishes that version (`.github/workflows/publish-pypi.yml`);
the release notes are the section of this file for that version.

## Unreleased

### Behaviour changes (changes results)

- **GeMClean now uses fast Högbom sub-minor loops by default** when
  `-mgain` or `-minor-to-threshold` sets the stopping rule (#541). Each
  minor loop fixes its candidate pixels at the start, so even unmasked images
  can change. After an automatic mask is made, the fast loop allows 12 major
  cycles by default. Other routes, including multiscale, keep 2. An explicit
  `-auto-mask-nmiter` still wins.
  Use `-no-fast-subminor` to restore the full pixel search and the two-cycle
  default. Set `image.fast_subminor: false` for image and selfcal, or
  `line.cube.extra_args: [-no-fast-subminor]` for line cubes. From 0.8.0,
  resume reruns earlier images, selfcal and line cubes affected by this change.
  On **UHF R0s**, the earlier fast loop exhausted its two masked cycles
  and missed the model-flux bound. The whole-PSF loop (#674) passed all
  five image bounds with a limit of 12. With that limit on both routes,
  median wall time on nash was 1,260.1 s for full search (R) and 1,005.9 s
  for fast CLEAN (RF) across three pairs. RF/R was **0.798** for wall time
  and **0.684** for CPU time (`research/fast-subminor-674.md`, amendment 1).
  On **L-band R3** (WD40), the fast loop passed the frozen image bounds
  on `9a7c0288` with the previous two-cycle limit. Costs are pending
  (`research/fast-subminor-r3.md`, amendment 3).
- **3C 286 and 3C 138 follow the published flux scale** (#615): the `nrao` and `pb2013` polarisation-calibrator models now follow
  Perley and Butler (2017). They were copied from CARACal's `nrao_xcal.yml`, which gives those authors' coefficients, defined
  about 1 GHz, with a reference frequency of 1.47 GHz, so Stokes I was right only there. At 578 MHz 3C 286 is now 6.2 % and
  3C 138 4.7 % brighter; at 3.4 GHz both are 4 % fainter. The polarised fraction and angle are unchanged, so Q and U in Jy
  scale with I. MODEL_DATA on those fields changes and **no longer equals CARACal's**; solves against it can change too. Not
  measured on real data. 3C 138 varies, by up to a third between epochs: the model is one epoch (2017.0), whatever the date
  of the data. `nrao` now refuses channels outside the paper's range (3C 286 0.05-50 GHz, 3C 138 0.2-50 GHz). From the
  0.8.0 release on, a calibrate stage finished by an earlier version is stale and runs again on resume, with the stages after it.
- From 0.8.0, resume reruns an earlier image or selfcal stage if any image used an automatic mask and no automatic
  threshold (#675), also when no threshold was given at all, which is an absolute one of 0 Jy. This includes options in
  `extra_args` and the final selfcal image.
  The line cube has its own settings and always supplies an automatic threshold.
- An apply stage with a `gainfield` of `nearest` (#671) and a line stage with `line.imcontsub` (#646), finished by an earlier
  version, are stale too from 0.8.0 on; see Fixed below.
- A stage that an upgrade makes stale is first checked for edits, like any other: with a changed configuration or changed
  input files it is refused until `--force`. Until now calibrate, apply, image and selfcal stages from before 0.7.0 ran again
  with the edits. A default that a release changed does not count as an edit. One edit cannot be seen: `xf_calwt: false` written out
  under 0.4 to 0.6 and since changed to true, because those versions recorded the default the same way.

### Fixed

- GeMClean now reports `Diverged` when the multiscale loop detects divergence (#681).
  The log, run and final cycle previously could disagree. A warning gives the cycle, channel
  group and Q before and after the cycle. Exit status, images and models are unchanged.
- GeMClean now uses the final CLEAN threshold once the automatic mask is complete (#675). With `-auto-mask` or
  `-abs-auto-mask` and no `-auto-threshold`, whether or not an absolute `-threshold` (alias `-abs-threshold`) was
  given (without one the final threshold is 0 Jy), CLEAN could report
  `Threshold` with the final residual peak inside the mask still near the mask level. This affected `single` mode
  always and `dual` when the loop that finished the mask left no gain for a continuation, on every CLEAN route.
  The default `image.auto_threshold` of 3 protected `snel image` and `snel run`.
- `gemclean -fast-subminor` (off by default in 0.7.0) could diverge in a deep clean without a mask, and end with a wrong or negative
  model flux (#674, also in 0.7.0). Its picks read a residual from which only the image-sized part of the PSF had been
  subtracted, as in WSClean. It now subtracts the whole PSF. Results with the option change wherever two candidate pixels
  are more than half the image apart (`research/major-single-541.md`, section 10). From 0.8.0, resume makes image, selfcal
  and line images of earlier versions again when their `extra_args` have the option. Very wide fields can still diverge,
  with and without the option (#678).
- Selfcal copies the image stage's image for round 1 only when the same `gemclean` build made it (#674). A selfcal run by
  itself after an upgrade could solve on an image of the old version and record it as the new one's. When the `gemclean`
  build has changed, such a selfcal now makes that one image itself.
- The table writer now refuses a damaged tiled header with a duplicate file sequence number. A partial write to one
  hypercube could silently undo writes to another (#653).
- Four read errors that became a default without a word are now refused or reported (#646):
  - A FEED `POLARIZATION_TYPE` that cannot be read stops the polarisation steps. It used to pass as linear feeds. Unwritten
    cells are still accepted.
  - With `image.average_channels_max_loss`, writing the model stops when gemclean's report does not give the averaging factor
    it used. The configured factor used to be taken instead.
  - `snel line imcontsub` leaves NaN the channels where a spectrum's unmasked channels do not determine the continuum
    spline, for example under a wide mask, counts such spectra (`underdetermined`) and warns. **This changes results:** those
    channels used to get an arbitrary continuum. The spectrum's other channels keep their continuum. Spectra with
    such channels, for example with blank band edges, differ from 0.7.0 in the last digits elsewhere too (5e-14 of a 1 Jy
    continuum in a test). Where few channels are left, or the knots are about as dense as the channels, the solve could also
    lose the continuum in the good channels and put up to all of it into the line cube; it no longer does.
  - The products of `snel line imcontsub` on an integer cube are floating point: float32, or float64 from 32 bits on, which
    does not hold every 64-bit integer.
  - `gemclean -replay` refuses a dump with a channel missing, or with a dirty image or PSF of another dump or channel; it
    used to load the first channels only.
- Skipped work and unreadable run state no longer end with exit code 0 (#647):
  - `snel run` refuses an empty `run.stages`, a `--force` stage when the list is empty, and `--force average` when nothing
    would be averaged. Each used to be dropped without a word.
  - `snel flagversions` (save, restore) and `snel weightversions restore` hold the run directory's lock while they work, and
    refuse when another snelkat command holds it or when the run's `state.json` cannot be read, since a stage may then be
    running on the Measurement Set. On Windows a running stage was never seen. Two limits remain: without a run directory
    there is nothing to lock, and a run kept elsewhere with `--run-dir` is not seen.
  - `snel report` refuses a damaged `state.json` instead of writing an empty report, and lists a calibration table that it
    cannot read, with the error.
- Read errors no longer pass as missing data in three more places (#671):
  - `snel applycal` with `gainfield` `nearest` took the solutions of the table's first field for every field when one FIELD
    `PHASE_DIR` was unwritten or could not be read. An unreadable one is now an error. An unwritten one affects only its own
    field, for which `nearest` is refused when that field is to be corrected and has rows. The same field no longer stops
    `parang` on the others, and an apply that cannot get its angles stops before it adds or writes a column.
  - `snel listobs` stops at a cell it cannot read; it used to call it undefined or leave it out.
  - `snel report` lists the stage summaries and receipts it cannot read, in the report and on stderr. They used to be left out
    without a word.
- An apply inside a caller's own write session no longer drops that session's lock on the Measurement Set. The first
  apply with `calwt` saves the weights before it adds or writes a column, so weights that cannot be read for that backup stop
  it with nothing written. A step that stops in the middle of a column still leaves the rest of it as it was; see the limits
  page (#646).

### Options (unmeasured at full size)

- `snel line imcontsub` warns when the continuum fitted under a mask is noisier than a single channel (issue #670). There the
  spline extrapolates, and the line flux can be far off. No pixel changes. `--blank-noise N` (`line.imcontsub.blank_noise`),
  off by default, makes such spectra NaN above `N` times the channel noise. Tested on synthetic spectra only.

### Memory

- Multiscale with the Fourier resync and f32 transforms (the default) keeps each scale's `2n` shape spectrum in f32, the
  precision its products were already rounded to: half the bytes per cached scale, every image byte-identical (issue #157;
  peak heap 5.07 to 4.87 GB on a 2,048² cut with 8 joined channels, `research/imaging-profile-157.md`).

### Fixes

- An explicit gridder grid smaller than the image is refused (issue #655): it panicked, or let image rows overwrite each other.
- A model prediction the gridder refuses (accuracy, channel order, too many w-planes) no longer leaves a new, zero MODEL_DATA
  column or half a prediction in that MS: gemclean, `snel image` and the line transfer plan all its blocks before they write
  to it (issue #655). With several MSs, `gemclean` checks them all before it writes to the first, down
  to the shape of every model cell, room for cells kept in an IncrementalStMan's buckets, and read-only files
  (issue #669). A full disk, a damaged file, or a full bucket of a column whose arrays are kept in another file can still
  stop a later MS.
- **A failed write could make a column unreadable, also in 0.7.0** (issue #676): when a new value found no room in a bucket
  of an IncrementalStMan, the bucket was left empty in the table. A MODEL_DATA of 512 channels and 4 correlations kept in
  the default 32,768-byte buckets is large enough. A value without room is now refused before its bucket changes, so the
  column stays readable; rows of the same put before it stay written. An
  IncrementalStMan whose bucket cannot hold one row is refused at creation; it panicked.
- **`gemclean -predict -channel-range` could write the model to the wrong channels, in 0.7.0**: in a variable-shape model
  column whose cells have channels and correlations swapped. Such a column is refused (issue #669).
- `gemclean -predict` refuses `-scale inf`, `-scale 0` and `-size 0 0`; it took them for any model image (issue #669).
- A measurement takes over another's gridder plan only when their gridder options are equal (issue #663): with another grid or
  image size the residuals were wrong. No GeMClean run is known to have been affected.

### Speed

- Writing a tiled column (MODEL_DATA, CORRECTED_DATA, FLAG) no longer reads each tile before overwriting it: a put of 1 MiB
  or more takes about a third of the time, the files byte-identical (issue #637). The selfcal apply took 0.56 s instead of
  0.69 s on a small synthetic cut with 4 threads; not measured at full size (`research/results/writer-637/README.md`).
  Such writes could hang in a child process forked after rayon's threads had started; children forked after `snel._core` is
  loaded now write on one thread.
- Predicting a model with few nonzero pixels (at most 1 in 64) works from a list of those pixels instead of the dense image
  and w-screen, in CLEAN's major cycles and in the self-calibration solve (issue #620). Every visibility is bit-identical.
  About 30 % less time per prediction on a small cut at 4096² in a 4-core container; a full prediction gains less, since its
  degridding is unchanged. Not yet timed at full size (`research/sparse-predict-620.md`).
- New gridder work grids are zeroed on all threads instead of one (issue #654): 142 to 51 ms per pass on 4 threads for two
  6160² grids in a container. Every output is bit-identical. Peak memory was the same in that
  test, 891 MB. Not yet timed at full size.

### Documentation

- The documentation, tutorials and API reference moved to https://snelkat.github.io/docs/, beside the project's website
  https://snelkat.github.io/. Every page at the old address, https://pythonic.nl/snelkat/, redirects to the same page there
  (`tools/docs_redirects.py`). The site is built by the website repository from this repository's `main`.

### Measurements

- **#430, cost on R0s, fair rerun** ([report](https://github.com/gijzelaerr/snelkat/blob/main/research/caracal-compare-430.md#result-of-amendment-14-fair-cost-rerun-of-r0s-2026-12-21-nash-measured)): replaces the
  provisional snelkat and stand-in figures in 0.7.0's notes. On nash, 16 cores of one socket, medians of 3: snelkat's CI wheel
  1,517 s, WSClean 3.7 + QuartiCal 0.2.7 built and tuned for the host 1,627 s. The wall ratio is 1.07 (1.40 before), at
  2.0 times the CPU time and a third of the peak memory. **Not at equal quality**: against the tuned stand-in snelkat missed two of
  the five frozen bounds (model flux 1.0049, bound 0.002; held-out rms 0.9989, bound 0.001); snelkat's images are unchanged, the
  stand-in's changed. CARACal was not rerun.

## 0.7.0 (2026-12-21)

The project has a new name, **snelkat** (command and package `snel`), a spectral-line chain, `split` and `ingest`
without CASA, a converter for CARACal configurations, and a faster calibrate, apply and imager read. **Not yet a
validated replacement for CARACal**: read Known limitations below first. Several defaults change
results; they are listed under Behaviour changes. A finished 0.6.0 run that is resumed repeats calibrate, apply, image and
selfcal and keeps flag, whose results are unchanged; `--keep-stale-code` keeps the finished stages.

This section is condensed. The entries as they were written during development, with file names, tests and archives, are in
[changelog-070-full.md](https://github.com/gijzelaerr/snelkat/blob/main/research/changelog-070-full.md).

### rang is now snelkat

The project, `rang` and `rang-core` are renamed to **snelkat**. How to switch:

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

### Highlights

- **Against CARACal 1.2.2 as shipped (#430).** On one UHF self-calibration and imaging cut (a development row) snelkat's
  images are within every frozen bound of CARACal's and of a WSClean 3.7 + QuartiCal 0.2.7 stand-in, **with the opt-in
  `-major-iteration-mode single`**; with the default `dual` they are not. The comparison is partial: the full UHF
  chain was not run and the held-out L-band row has no CARACal arm; the missing rows are #605, for v0.8.0. This release does
  not claim to replace CARACal. The cost figures are provisional ([correction](https://github.com/gijzelaerr/snelkat/blob/main/research/caracal-compare-430.md#correction-host-and-builds-of-the-timed-arms-2026-12-21-read-only-check-on-nash)), and a fair rerun is
  queued. Details under Known limitations.
- **Spectral line**: a `line` stage and `snel line` commands for model and continuum subtraction, Doppler regridding, cubes,
  3-D masks and QA (#192, #218).
- **No CASA for the first step**: `snel ingest` (MVFv4 to MS, #262) and `snel split` (#363).
- **`snel config from-caracal`** maps a CARACal configuration (#353).
- **Speed**: calibrate, apply, flag and the imager's MS read are faster on development cuts; see Speed and memory.
- **New by default**: the Xf solve weights as CASA's `calwt` (#458); CARACal's madmax flags on all-Sd selfcal (#436);
  `run.stages` no longer lists `selfcal` (#362).

### Timings against 0.6.0

| input | stage | 0.6.0 wall s | 0.7.0 wall s | 0.7.0 / 0.6.0 | CPU s 0.6.0 → 0.7.0 | peak RSS GB 0.6.0 → 0.7.0 |
| --- | --- | ---: | ---: | ---: | --- | --- |
| dev-img-3k | image | 530.2 | 430.5 | 0.81 | 9,242 → 9,673 | 18.39 → 18.21 |
| dev-cal | calibrate | 1,268.8 | 217.2 | 0.17 | 3,558 → 1,575 | 5.47 → 4.58 |

Medians of three alternating pairs on two development cuts (#407), on an exclusive host with 36 threads: 2 × Intel Xeon
E5-2695 v4 (2.10 GHz, 36 cores, AVX2, no AVX-512), 528 GB RAM, Ubuntu 24.04.5 LTS. 0.6.0 is the PyPI release; 0.7.0 is main
at `2fea8783`, before the rename to snelkat; the later code changes are the rename and the resume rules. The full-size timing
(UHF gate run D) is left to the next release. Archive:
[0.7.0.json](https://github.com/gijzelaerr/snelkat/blob/main/research/results/release-timing/0.7.0.json).

### Behaviour changes (changes results)

Defaults and common paths first.

- **`run.stages` defaults to `[flag, calibrate, apply, image]`** (#362): a configuration without `run.stages` no longer
  self-calibrates; add `selfcal` for it. The first run gives the 1GC image in minutes (selfcal was 1 h 43 min of the
  showcase's 2 h). Configurations that name `run.stages` are unchanged.
- **`calibrate.xf_calwt` is on** (#458): every Xf solve weights its cells as CASA's `calwt` scales them by the pre-applied
  tables. UHF held-out run, Xf step against CASA 6.7.6 on the same tables at 873-877 MHz: 24.9° -> 0.91° (median 0.005°);
  3C 286 simulation: 0.054° -> 0.012°. Costs 0.006° against the noiseless truth and about 45 % more Xf solve time.
  `calibrate.xf_calwt: false` gives 0.6's weighting. A calibrate stage made by 0.6.x is stale and runs again.
- **CARACal's madmax is on for all-Sd selfcal** (#436): `selfcal.solver_flags.mode` defaults to `auto`, QuartiCal 0.2.7's
  `mad_flags` after each Sd solve when every `selfcal.terms` entry is Sd, no pass otherwise. Results change for every such
  configuration that did not set the key (0.26 % more cells flagged on #65's cut), and its selfcal runs again. Sp, Sa and
  mixes with Sd are unchanged (not measured). `solver_flags: {mode: off}` gives 0.6.0's results. With the pass and
  `-padding 1.3` selfcal gives CARACal's final image on #65's cut (Q3 1.0001, Q2 0.9997, Q1 1.0002; flags Jaccard 0.992
  against QuartiCal).
- **Time averaging** (`calibrate.average_time`, `selfcal.average_time`, #468): weighted sums add each source row in turn,
  so results no longer depend on `data.memory_limit_gb`. Rounding-level changes wherever averaging is on (dev-cal: B
  1.9e-9 in 3 cells, Df 9.2e-9 in 3, CORRECTED_DATA 1.1e-7 in 2,588 of 2.3e9).
- **Pre-averaged solves, zero weights** (`calibrate.average_time`, `average_freq`, #537): an averaged cell whose samples are
  unflagged but all weigh 0 stays unflagged at weight 0, as in CASA. Before, zero-weight cross hands (an archive's
  WEIGHT_SPECTRUM after `split`) flagged every G solution. The averaged G now equals CASA's within 4.9e-6.
- **Small weights and faint models** (#427, #501): the determinant limit of the `diag_complex` solves (G, B, selfcal `ap`,
  `solve_dd`) and `solve_dd`'s `phase` CG threshold are relative to the gain's scale when that is below 1. Such gains used
  to come back as 1, unflagged (LOFAR's raw weights of 2.3e-12). Unchanged where the largest `w |m|^2` is 1 or more. A hand
  with no model on any baseline now has SNR 0 (was 9999999), is flagged with `minsnr`, and leaves `nParOK`, as in CASA.
- **Selfcal round with an empty model** (#502): the solve is skipped with a warning and the last solved gains (or unit
  gains) are applied; before, the data were fitted to a zero model.
- **The A step takes the section's `interp`** (#493): a `type: A` term without `interp` uses the mode its section's
  pre-applies share, else `linear`. Before, `linear`'s flags around a flagged K, B or Gsec solution reached FLAG and then
  F. Changes only sections whose pre-applies all use one non-`linear` mode; the step records `interp_from: section`.
- **Kcross table SNR is 0** (#474), as CASA writes it, not `|delay| / err`. Delays, errors, flags and outputs are unchanged.
- **Calibrate summary** (#473): top-level `fluxscale`; `spectral_index` is null unless the fit had order 1 or more (was
  0.0); `fitted_flux_err_jy` is the window's error with one window (was 0.0); new `fit_order`, `valid_windows`,
  `per_window_flux_err_jy`, `per_window_num_sol`. The F table is unchanged.
- **WEIGHT_SPECTRUM presence** (#382, #592): judged on rows spread over the MS, not row 0. All written: used. None
  written: WEIGHT. A mix or another shape: refused with the rows named. The direct solve APIs (gaincal, K, bandpass, polcal,
  selfcal) follow the same rule for WEIGHT_SPECTRUM and SIGMA_SPECTRUM, where they used to fail. `gemclean` run alone keeps
  WSClean's row-0 rule.
- **Non-finite inputs** (#381, #507): GeMClean flags a selected row with NaN or infinite UVW and gives a non-finite weight
  weight 0, and says how many. `core_imaging.read_ms_inputs` does the same; the Python gridders refuse a weighted row with a
  non-finite uvw (they returned a wrong or all-NaN image). Calibrate's solves count such cells (`nonfinite_cells`) and warn;
  solutions unchanged. Finite data are unaffected.
- **wgridder, NaN under zero weight or mask** (#558): no longer gridded; before, as in ducc0 0.42.0, the whole dirty image
  became NaN. No pipeline path reached it.
- **Forced `apply`** (#557) starts from the weights its last attempt started from, as it did for flags. Before, a rerun
  without `data.write_weights`, `apply.calwt` or `apply.reweight` kept the earlier attempt's weights. The replaced weights
  are kept as weight version `snel_rerun_<time>`.
- **MSv4 stores**: a row flagged only by FLAG_ROW on a store from the MSv2 converter is now treated as flagged (#193; it was
  calibrated and imaged); the flag stage's writes are counted, so a later apply rerun no longer restores the flags saved
  before it (#555). Conversion refuses a partly written WEIGHT_SPECTRUM (it mixed in WEIGHT) and converts phase centres given
  in degrees (#583).
- **`snel lightcurve`**: `flux_jy` changes in the last digits (#482: at most 6.3e-15 of the mean amplitude; phase factors by
  recurrence; `SNEL_LIGHTCURVE_METHOD=direct` gives the old bytes). A stale, failed or running `image` or `selfcal`, or a
  later finished stage, now refuses the MODEL_DATA subtraction (#213, #562; `--allow-stale-model`, `--no-model`).
  `--weights ms` follows #382's rule. Sexagesimal `--position` is read as astropy reads it (#471): `12h30s` and `0d15s`
  were read as 12h30m00s and 0d15m00s (60 times off) and are now refused; `30m` and `15s` alone are arcminutes and
  arcseconds. `--field` follows CASA MSSelection (#588): digits are a FIELD_ID first, `"NAME"` is a name only, a name on
  several rows is refused. With `--gridder wstack` 2048² snapshots pad to 2464 instead of 2460 (#400), which moves the CPU
  image by up to 7.7e-3 of the peak (1.6e-4 in the inner half); the default gridder is untouched.
- **`applycal` and `gainfield`** (#585), as CASA 6.7.6: a digit string is a field ID first, `'"NAME"'` a name only; of several
  fields with one name, the lowest ID with solutions is used, not a pool. An unwritten spectrum column is left alone with
  `calwt`; a partly written one is refused.
- **`apply.reweight`** (#580): unflagged NaN or infinite visibilities no longer enter the block noise, nor bias the pooled
  variance of `fill` low.
- **Fluxscale** (#581): non-finite gains are left out and an underdetermined spectral fit is a clear error, not a crash.
- **`solint`** given as a boolean, NaN or infinity is refused (#586; NaN merged all rows into one interval).
- **`snel mosaic`, `pbcor`**: the FREQ axis is read in its `CUNIT` (#559; `GHz` headers gave a beam 10^9 too low), and images
  with several planes are refused; fields across RA 0h or l = 180° get the right centre (#545; the grid spanned half the
  sky); a galactic pole inside a pointing gives a SIN grid that holds it (#560); a warning when restoring-beam areas differ
  by more than 5 % (#561; the inputs are still combined at their own resolutions, a common beam is #140).
- **`snel formats convert`** (#594): a QuartiCal store's scans are joined (only the first was read) and flagged H5parm
  solutions get weight 0 (were 1). Partitions on other frequencies or antennas are refused; `h5parm.write` refuses names it
  would truncate; sky lists refuse a spectral index with a non-positive `freq0` and negative Gaussian axes.
- **FITS headers from `gemclean`**: `TELESCOP`, `OBSERVER`, `OBJECT`, `DATE-OBS`, `WSCFIELD`, `WSCWEIGH`, `WSCGAIN` and
  `WSCMGAIN` as WSClean 3.7 writes them, plus `MJD-OBS` and `RADESYS`; SPECSYS follows the window's MEAS_FREQ_REF (#525; it
  was always TOPOCENT). Pixels are unchanged.
- **`gemclean -fits-mask`**: an all-zero mask cleans nothing, as in WSClean (#570; it was refused, which stopped line cubes at
  the first line-free channel). Integer FITS masks and models are refused by name and model frequencies are read in their
  `CUNIT3` (#575).
- **`flagdata`**: `mode=shadow` follows CASA where fields share a TIME (#579: UVW comes only from the selected group's rows);
  `autocorr=True` outside `manual` is refused (#578; it was ignored).
- **Flagging, custom strategies only**: `antenna_outliers` leaves unflagged NaN out of its median (#186);
  `uvcontsub_flagger` with `transform_precision: complex64` uses NumPy's FMA modulus as Tricolour does (#548; the host re-read
  is not done). The default `float64` is unchanged.
- **Spectral line** (new in this release; for users of `main`): transfer-model zeroes autocorrelation rows as WSClean
  `-predict` (#200); regrid weights follow CASA mstransform, `--weights propagated` keeps the old rule (#204); the `cube` step
  images CORRECTED_DATA when there is no Doppler regrid (#571; it imaged raw DATA); descending-frequency MSs and mask cubes
  are matched by frequency (#574); `line qa` leaves out autocorrelations and other fields (#572); a rerun starts from clean
  products and flags, and refuses changed subtraction settings (#573); cubes of one channel, all-NaN planes and zero RMS
  are handled or refused by name (#577).

### New options and commands

Options are off by default and leave outputs and stage hashes unchanged when off. "Unmeasured" means unmeasured on real data at
full size; those options wait for a batch run
([batch-list.md](https://github.com/gijzelaerr/snelkat/blob/main/research/batch-list.md)).

#### Data in and out

- `snel ingest SOURCE OUT.ms` (#262): a MeerKAT MVFv4 archive into an MS without python-casacore, on Windows and macOS too
  (extra `meerkat`). Selection by scan, target, antenna and channel, `--quack`, `--flags`, averaging in the same pass. Equal
  to katdal 0.24's `mvftoms.py -f` bit for bit on a synthetic archive (row order and FLAG_CATEGORY apart); not yet run on a
  real block. `--overwrite` replaces the old MS only once the new one is complete (#589).
- `snel split MS OUT` (#363): selection and channel and time averaging, no CASA. Checked against a loop reference; **not yet
  read against CASA mstransform**. `--chanbin` is about 29 times faster than its first version (#538: 69.6 -> 2.4 s on a
  synthetic cut), and time-and-channel averaging a further 4.7-5.3 times faster [g]; the 194 GB case that took 2.6 h is not re-timed.
- `average` section (#399): `snel run` flags at native resolution, averages, then calibrates on the averaged MS.
- `snel sdp-cal SOURCE MS OUT` (#395): SARAO SDP's archived K, B and G as CASA tables. Equal to katdal's `applycal` to 5e-6 on a
  synthetic archive; **not compared on a real archive**. The table bridges channels where the bandpass is invalid (katdal
  flags them); `OUT.json` lists them.
- Weight versions (#536): the MS's own WEIGHT, SIGMA and spectra are saved once as `snel_original` before the first weight
  write; `snel weightversions MS list | restore [NAME]`. One more float per visibility on disk, only when weights change.
- `snel flagversions MS|STORE list | save | restore | delete` (#205), CASA's flagmanager as a command.
- `snel flagdata` clips `FPARAM` and `SNR` of calibration tables (#584); `tfcrop` and `rflag` on tables stay refused.
- `gemclean a.ms b.ms ...` images several MSs as one (#135); `snel image` still takes one.

#### Configuration, runs and reports

- `snel config from-caracal CARACAL.yml` (#353), clean-room from CARACal's key names; every key not mapped is listed with its
  reason. Not yet checked against CARACal 1.2.2's own shipped configurations.
- `snel report RUN` (#342): static HTML and JSON of a run. `snel qa IMAGE` (#394): astrometry and flux scale against RACS, NVSS
  and SUMSS files, also an MCP tool (#587: FREQ units and missing beams); not yet compared with aimfast and PyBDSF on real fields.
- `snel replay RECEIPT --into DIR` (#391): reruns a receipt on copies of its inputs and compares. Receipts (version 6, #315)
  record the working directory, dependency versions and CPU features; one current receipt per stage across a resumed run (#280).
- `snel example ms-to-image DIR` (#316): the quickstart from the package alone.
- `flag.strategy` takes a map by role or field (#199) and names (#197): `tricolour:default` ships; `caracal:*` files are fetched
  once and checked by SHA-256. `flag.pre` (#201) runs `flagdata` calls before the strategy.
- `data.memory_limit_gb: auto` (#251) and `data.processes: auto` (#289) read the booking, cgroup or batch job.
- `SNEL_PROFILE=1` writes per-stage wall, CPU, memory and I/O (#443); calibrate records seconds per term, split into read,
  prepare, solve and write (#312).

#### Flagging

- `flag.known_rfi: meerkat_uhf` (#182) and `meerkat_s` (#183); `flag.line_safe` with protected channels and Galactic HI (#196,
  unmeasured).
- `apply.target_flag` (#184): a Tricolour strategy on the corrected target, as CARACal does; its gain is not measured.
- Strategy task `antenna_outliers` (#186): scan-long antenna-local RFI; unmeasured.
- `sum_threshold` `input_flags: missing` (#181), AOFlagger's rule for flagged samples. Simulated A1: false positives on clean cells
  0.243 -> 0.218 for 0.6 points of strong-RFI recall; unmeasured.
- `transform_precision: complex64` (#185) repeats Tricolour's FFT bit for bit; the default differs by about 2 ulp (413 of
  A1's 530 differing cells).

#### Calibration and self-calibration

- Polarisation strategies for a calibrator of unknown polarisation (#97): `Xfparang+QU`, `Dflls`, `qu_from`,
  `snel polfromgain`. Match CASA 6.7.6 on a simulation (X 0.2°, Q and U 6e-5, Dflls 4e-5); the whole chain on real data is
  not run. Df `exact: true` (#418), full Jones leakages: experimental, unmeasured.
- Xf 180° branch jumps (#527, #598): a solve warns (`XfBranchJump`) and records them; `branch: continuous` moves the
  channels. The table is unchanged by default. The `branch` key now reaches the solve. #595's change of 3C 286's angle with
  parallactic angle was read as Faraday rotation, not a defect.
- `skip_filled_b` on Xf, Df and KCROSS (#92): flags solutions where B was interpolated. UHF run D, Xf p95 10.67 -> 0.517°;
  held-out run H 5.33 -> 2.10° (limit not met).
- `calibrate.refant: auto-quality` (#96); K `estimator: casa` (#100), CASA's FFT delay, further from truth than the default;
  `calibrate.k_error: sandwich` (#101), delay errors at 0.99-1.01 of the scatter on simulations (default 0.52-0.77);
  `calibrate.phase_least_squares` (#428). None is measured on real data at full size. Time interpolation `nearestvalid` (#446);
  `linear` and `nearest` equal CASA's, which do not skip flagged solutions.
- `apply.reweight.mode: stokes_v_diff` (#417): keeps short baselines' weights within 0.12 % under slow Stokes V in simulation,
  where `stokes_v` halves them; unmeasured. Reweight warns about fields too short for `minsamp`, and `image` refuses a field
  left with zero weights (#475).
- Selfcal: Sp `solver_step: least_squares` (#533) and Sd `start: phase` (#535) fix, on simulations, solves that stall or end
  on a delay sidelobe from large starting phases (phase p95 151-171° -> 13-15°, and 169-172° -> 34-36°); unmeasured. Terms
  take their own `minuvw_m` and `gain_clip` (#126); breizorro masks work for image 1 after an `image` stage (#127);
  `cleanmask_shallow` (#551, did not help on the synthetic cut).
- Library: an optional joint direction solve for DD gains (#420), a null: no speed-up.

#### Imaging

- `gemclean -major-iteration-mode single` and `-fast-subminor` (#541): WSClean 3.6's and radler's behaviour. With both, simulated
  fields match WSClean 3.7 `single` in model flux, per-point flux (±0.005 %) and support (0-1 pixels). `-radler-residual`
  closes the rest of the `dual` gap to WSClean. On real data see #430 under Known limitations.
- `-padding` (#65), `-super-weight`, `-weighting-rank-filter`, `-weighting-rank-filter-size`: WSClean's weighting flags; they agree
  with WSClean 3.7 to 4.0e-6 of the dirty peak. `-padding` was the whole imager part of #65's flux gap.
- `image.primary_beam: katbeam | mauch` (#166) and `image.alpha_pb` (#167): beam-corrected images and spectral index (0.002 on
  a simulated sky). On real data WSClean with EveryBeam 0.9.1 differs by up to 0.318 in α, median 0.127, all from the beam model;
  katbeam matches the holography. A rerun overwrites its files (#582). `snel pbcor`, `snel mosaic` (#168).
- `-no-negative-from-scale` (#419, no useful difference on its cut), `-fits-mask-after-auto` (#551).
- `lightcurve --wstack-layers`, `--wstack-kernel`, `--wstack-padding` (#217): at WSClean's defaults the w-stacking floor is 1.9 %
  of the peak at the edges.
- `snel stability` (#383), a research tool: how far a clean moves for an input change far below the noise. Simulated L-band
  fields: 1e-5 of the model flux.
- `gemclean -help` lists the WSClean options it refuses and why (#164).

#### Spectral line

A clean-room port of the steps of CARACal 1.2.2's `line` worker. Gate L-1 (#192): every row that was run passes against CASA,
WSClean and contsub on one ESO 137-006 cut after post hoc changes to the L1 and L6 rules (the channel list CASA is given, one
field at a time, and WEIGHT_SPECTRUM within 1e-6 for nearest and 1e-3 for linear). Not run: SoFiA-2 parity, injected sources, cost,
and the second data set.

- The `line` stage (#218), off unless listed in `run.stages`; `snel line caracal FILE` maps a CARACal line section.
- `line transfer-model` (#200), `line subtract` (#202), `line uvcontsub` (#206), `line regrid` to BARY or LSRK (#204), `line image`
  in channel batches with a 3-D mask (#208, #210), `line mask` by smooth+clip and `line sofia` (#212), `line cube` (#171),
  `line imcontsub` (#214), `line qa` (#216).
- `line.doppler.one_pass` (#221) writes only the regridded MS. `gemclean -doppler-factors` (#226) grids each visibility at its own
  frame frequency, with no regridded MS; unmeasured.
- `line mask --boxcar-f64` (#547); cubes are streamed or processed in blocks (`imcontsub` peak 2,075 -> 816 MiB on a 128 MiB cube).

### Refused or warned about earlier

- `config check` and `run` report every problem at once, before anything is written: unknown reference antennas (#322), missing or
  unparsable strategies and masks (#323), missing columns (#324, #327, #329, #333), `apply.target_flag.strategy` (#553),
  selfcal `{field}` masks (#554), bad `image.scale` and coarse pixels (#328), a missing `gemclean` (#388), `sum_threshold` windows
  (#549), selfcal and line keys (#576), ignored `calibrate.model` keys (#76, #77), out-of-range selfcal arguments (#593),
  light-curve arguments (#588).
- Warnings: strategies written for 209 kHz channels on wider ones (#203), B or K per scan without `combine: scan` (#109), negative
  weights (#507; used as given; non-finite polcal cells act as flags, #591), an MS changed outside snelkat since the last stage (#276; `--strict-inputs` refuses).
- Each stage records its input files' digests (#274) and the code that made it (#272): a changed input is refused until forced; a
  stage made by a release whose outputs changed since is stale and reruns (`--keep-stale-code` keeps it). A stage without a
  record counts as made by 0.6.0 or earlier. `flag.pre: []` no longer enters the flag stage's hash, which had made a finished 0.6.0
  flag stage refuse to resume.
- A failed stage marks later stages stale (#556). An unreadable MS or damaged table is a message and an exit code, not a traceback
  (#340, #379, #105, #563).
- UHF and S band warnings point to their gate notes (#341).

### Speed and memory

Outputs are byte-identical to before each change unless an entry says otherwise, checked by the gain-hash and output-hash
references and by comparing every table and image on the cuts. **All figures are cut timings** on development fixtures: [n] nash
(36-core Linux, shared with other jobs), [g] glacier (Windows desktop). Each is against `main` at that time, so they do not
multiply.

- **Calibrate.** Large blocks stay on glibc's heap: dev-cal 360 -> 314 s, peak 5.2 -> 7.2 GB within the 8 GiB limit [n] (#523, Linux;
  `SNEL_MALLOC=0` turns it off). Secondary section beside the polarisation solves: dev-cal 947 -> 718 s [n] (#82), Windows too (#455, 58.5 -> 49.3 s
  [g]). Per-block passes 423 -> 375 s [n] (#517); the A step beside the apply 383 -> 362 s [n] (#521); cached reads as views
  495 -> 452 s [n] (#454); Df gauge sums in the core 1,470 -> 1,270 s [n] (#80); channel chunks read their own channels,
  Df 488 -> 67 s at 2 GiB [g] (#478); `average_freq` 439 -> 428 s, no gain claimed [n] (#513). Kernels: Df solve 14.4 -> 3.0 s
  (#485), then 2.55 -> 0.62 s [g] (#509) and AVX2/AVX-512 bodies (#518); Df's reported errors move by at most 2.3e-15 (#485).
  KCROSS and Xf in parallel over channels (#484); G and B cell index (#486); `delay_and_offset` 162 -> 119 s [n] (#414);
  `model_divided` 4.9 times faster [g] (#569); `calwt` factors once per solve (#543); predict -7 % CPU [n] (#445).
- **Apply.** One pass for all target groups (#441), overlapped with I/O (#450: dev-cal 270 -> 172-208 s [n]), compact tables (#476,
  #566), 64-channel tiles (#516), with `calwt` 368 -> 122 s and 11.9 -> 6.3 GiB [n] (#469), new columns written once (#85).
- **Flag.** Reads and writes overlap the kernel: 711-745 -> 603-610 s, 2 GB more memory [n] (#174). SumThreshold's box filter,
  amplitudes and buffers (#448, #544, #179); per-row Python loops gone (#564). Flag versions: 14.0 -> 6.0 s a save [n] (#467, #249,
  #457).
- **Selfcal.** The madmax pass folded into the Sd solve: 219 -> 14.6 s a round, the run 2,766 -> 2,350 s [n] (#435, #466); apply without
  copies (#567); the model column is written without reading it first (#481).
- **MS reader and writer.** No tile buffers for ordered reads (#439, #461), wide column puts (#442: FLAG 87 -> 5 s [n]), a kept reader
  in the writer (#491), a sized tile cache for reads out of order (#242), opt-in direct reads on Windows (`SNEL_READ_SCATTER`, #462,
  #529), MSv4 selections decoded once (#550).
- **GeMClean.** Parallel MS read: 63 -> 15 s [n] (#440, #453, #447, #465); imaging weights 27.6 -> 9.1 s [n] (#470, #496); joined minor
  loop 4.93 -> 2.75 s [g] (#487); multiscale -14 % in `find_maxima` under a mask (#412, #432) and prefetch 24.7 -> 20.1 s [g] (#512).
  Peak memory: PSF and major cycle hold two w-planes, or one with `-reorder` (#498, #500, #503), uvw and images freed early (#504,
  #505, #506), read buffers (#464, #489); the memory estimate follows (#528).
- **Light curves.** 32 positions on dev-img-3k: one DFT pass 96 -> 62 s (12 threads), then phase recurrence 67 -> 34 s (10 threads) [n]
  (#482); slab reads (#565).
- **Other.** Wheels use AVX2 at run time in the calibration, multiscale and writer loops (#552; most kernels stay at SSE2, #479, where a
  wider build measured null). `cal_apply` rotation (#483), the field cache (#78, #79, #477) and the convolver (#480) gave no wall-time
  gain. Measured null and not shipped: multiscale spans (#488), concurrent flag calls in the A step (#521), PGO and fat LTO (#421), a
  phasor recurrence for the gains (#414), a NumPy-to-Rust move in apply (#450).
- Closed as null: the learned warm start for gain solves is removed (#41); no pipeline path used it.

### Fixes

- Tables with columns removed by casacore are read (#514). Files with a byte-order mark are read (#387). macOS takes casacore's
  table lock (#402; its two-process test has not run on macOS, #370). Flag versions whose names differ only in case are refused (#386).
  A Windows race between a flush and a reader is gone (#497).
- `calibrate.solver_flags` on a second B or G no longer fails (#431). `snel listobs` reads windows and polarisation set-ups of
  different sizes (#590). `line image` handles fully flagged channels (#208).
- `snel watch`, `run_status` and receipts survive a file being replaced (#522, #438); MCP: elevated jobs are seen as alive, more
  `gemclean` options, MSv4 stores (#472).
- Stimela Ninja recipe (#70, pull request #72 by Sphesihle Makhathini): reads the Stimela 2 cabs; order your own steps with
  `after=[...]`, the cabs have no `ms` output any more; pins Stimela Ninja 0.2.0b1.

### Development

- Gates: an output-hash gate in the checks and CI (#367, #390, #433, #459, #508, #515), a determinism matrix (#434; bit-identical at
  1-16 threads and 1-2 processes, and with polarisation, Sd and multiscale), thread-identity and metamorphic tests (#162, #125, #423).
- The quick check runs the whole suite and a Linux leg (#429); flaky tests (#444, #449, #452); a memory-guard test whose child now
  waits for a sample (#600, #604). Building needs Rust 1.89 or newer; the pin is 1.100.1 (#519).
- Options merge on a cut and are claimed at a batch run (#510). Bench fixtures (#492, #494, #520), release timing (#407), GPU
  parity (#368, #389, #405), the heavy lock (#373, #410), GeMClean's `-reorder` memory test (#32).
- Docs: checking results (#344), docs for refusals and imaging (#341).

### Known limitations

[docs/limits.md](https://pythonic.nl/snelkat/limits.html) has the full list, with the reports.

- **GeMClean can stop at the mask level (#675).** With `-auto-mask` or `-abs-auto-mask`, a lower absolute
  `-threshold` and no `-auto-threshold`, CLEAN keeps the mask level in `single` mode and in `dual` when the
  loop that finishes the mask reaches `-mgain` or otherwise leaves no gain for a continuation. It reports
  `Threshold` with the residual peak inside the mask still near the mask level. Adding `-auto-threshold 0.01`
  avoided this in the tested case with `-threshold 0.002`. The fix is for 0.8.0.
- **CARACal comparison (#430), incomplete.** CARACal 1.2.2 as shipped (K), WSClean 3.7 with QuartiCal 0.2.7 (Q):
  - R0s, UHF selfcal and imaging cut, development row: with `-major-iteration-mode single`, comparable with K and Q within every
    frozen bound (against K: held-out rms 0.9996, residual rms 0.9958, flux 1.0007, image difference 0.083σ). With
    the default `dual`: **not comparable** (residual rms 1.040, flux 0.725, 0.268σ). `single` was rerun after `dual` had been read
    (amendment 10, post hoc) and on a newer build. The planted-source test failed in `dual` (1.028) and was not rerun.
  - R1, the full UHF chain: not run. R-F, the flagging comparison: not run.
  - R2, full L-band chain: reported, not gated. CARACal's calibration flagged 42 of 62 antennas, so every arm images 20.
  - R3, held-out L band: comparable with Q (selfcal and imaging only, `single`). **No claim about CARACal**: that arm was dropped, as
    its calibration was predicted to lose at least 46 of 63 antennas. The strategy's windows were written for 209 kHz channels and ran
    on 836 kHz (63.1 % flagged), and the Sd solves stopped at 50 iterations (12 % converged).
  - snelkat's calibration and flagging were not gated against CARACal's on any row.
  - Cost, R0s only and **provisional** ([correction](https://github.com/gijzelaerr/snelkat/blob/main/research/caracal-compare-430.md#correction-host-and-builds-of-the-timed-arms-2026-12-21-read-only-check-on-nash)): snelkat 1,651 s, K 13,354 s, Q 2,313 s (nash, exclusive,
    16 threads, medians of 3). Q ran a portable WSClean package without AVX2 or FMA against snelkat's AVX2 build, and the Q and
    snelkat rounds shared one Measurement Set instead of fresh copies. K's own time is unaffected (its CubiCal on one thread, as
    shipped), but any ratio to it uses the old snelkat time.
  - The missing rows are #605, for v0.8.0.
- **`dual`, GeMClean's default major-iteration mode, leaves faint flux in the residual**, as WSClean 3.7's default does (#596). Use
  `-major-iteration-mode single` (in a run, selfcal included: `image.extra_args`).
- **UHF and S band run and are not validated** (#11, #18 closed as accepted limits; the missed rows are #530). UHF: 3C 286's Xf can jump
  by 180° where its polarisation is low, which flips Stokes U and V (#527; a warning, `branch: continuous` is opt-in).
- **Sd self-calibration can stall at 50 iterations** at low signal-to-noise (#534). Read `converged_fraction` in the selfcal summary.
- **Self-calibration absorbs part of the gain error into the model** (#124). GeMClean against WSClean (gate 3c) scatters 1.2 % on
  compact sources (#409).
- **Spectral line**: no channel-range ingest of 32k data with SDP calibration applied, as `mvftoms -C -p --applycal` (#194;
  `snel ingest --channels` and `sdp-cal` do parts); no u=0 stripe flagger, CARACal's `flag_u_zeros` (#198); nearest regridding onto
  the common grid can shift a line by half the track's Doppler drift, 0.33 km/s in one simulation (#539; use `linear`); 3-D masks are
  not compared with WSClean (#210).
- **`snel sdp-cal` is not checked on a real archive** (#395), nor `snel qa` on real fields (#394), nor the unknown-polarisation
  strategies end to end (#97).
- **`gemclean` crashed for one user on a 10.6 h track** (3.6e9 visibilities, #57). Not reproduced; worker stacks are 64 MiB since 0.6.0;
  the cause is open.
- Weights overwritten by rang-core 0.6.0 or earlier cannot be restored by snelkat (#540); since 0.7.0 the originals are kept.
- A clean into noise can move after an input change far below the noise (#68, #383).
- GeMClean `-multiscale` runs its minor loop in f32 by default (since 0.6.0). On a real field this moves a deep model by about 0.2 %:
  65.9103 Jy against 65.7713 Jy with f64 (#531). `-multiscale-double` (in a run: `image.extra_args: ["-multiscale-double"]`)
  reproduces the f64 result; use it above a dynamic range of about 1e4 or to match an earlier f64 record.
- Full-size timings are not measured (#407). Timings of GeMClean against WSClean and of CASA `gaincal` date from a Windows desktop with
  WSL; a rerun on nash is planned after the release.

### Issues

From `gh issue list --milestone v0.7.0` on 2026-12-21. The entries above name the issues they answer; this lists the rest.

- **Open on v0.7.0**: #430 (comparison, shipped as partial; the missing rows are #605 on v0.8.0), #407 (timings, above), #600 (fixed on main, closes at the merge).
- **Closed as accepted or explained**: UHF band (#11), S band (#18), dirty-image misses against WSClean (#408, #437: WSClean's small
  inversion accounts for over 99.9 %), the deep-model drift (#531).
- **Closed, measured or done without an entry**: full-size profiles of flag and image (#146, #173), `-beam-band` re-timed (#131), memory-limit
  model (#463, #532), the UHF sky predict re-timed (#415: 941 s), FITS header keys (#163), weight-grid flags (#138), a CASA `tclean`
  cross-check (#377), tables past 4 GiB (#270), CI on main and before hand-back (#365, #526), Stokes V light curves (#62), the MCP
  benchmark (#27), AOFlagger reports (#195), 0.6.0's #1, #7 and #15.
- **Closed, not planned**: #79 (null), #121, #130, #420 (null), #449, #460 (null), #488 (null), #490, #495, #499, #511 (null), #546, #568.
- **Moved to v0.8.0, visible to users**: #57, #124, #194, #198, #394, #395, #409, #527, #530, #534, #539, #540, #596 (above); speed: #456, #479, #524,
  #222; self-calibration against CARACal on more data #65; direction-dependent stage #396, #98, #99; flux models #95; defaults to decide
  #93, #94; bandpass across gaps #91; line continuum quality #224; Obit as an oracle #73; the MIT rewrites #326; high-cadence imaging #597, #228, #229, #233.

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
