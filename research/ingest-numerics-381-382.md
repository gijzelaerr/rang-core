# Non-finite inputs and WEIGHT_SPECTRUM presence at ingest (#381, #382)

2026-12-12, branch `ingest-numerics-381-382`. Engineering and correctness
(AGENTS.md: ordinary checks, no frozen note); audit rows 16 and 17 of
`research/correctness-audit-2026-11-13.md`.

## 1. What was open (re-verified on origin/main b9ca196a)

- **#381, gemclean's reader** (`core/src/gemclean/input.rs`, the image
  stage's and `gemclean`'s): non-finite DATA was already weighted 0
  (`stokes_cell`, `stokes::cell`), but a NaN or infinite UVW went to the
  gridders unflagged, and weights were multiplied unchecked. Reproduced with
  main's extension (`gemclean_inputs`) on W2's synthetic MS
  (`tests/test_w2_commands.make_ms`, field CAL) with UVW[3, v] = NaN,
  WEIGHT[5, XX] = NaN and WEIGHT[8, YY] = inf:
  - row 3: uvw `[3795.6, nan, -3405.5]`, FLAG_ROW false;
  - row 5: Stokes I weight NaN (NaN × 4, then `yy < NaN` is false);
  - row 8: Stokes I weight 5.07, the XX weight alone (the infinite YY
    weight lost the min).
- **#381, calibrate**: closed before this branch. `cal_gain.finite_cells`
  (from the 2026-11-13 audit) flags and zeroes non-finite data, model and
  weight cells for the gain, delay, polarisation and streamed solves
  (`cal_gain.py:405`, `cal_delay.py:264`, `cal_pol.py:934`,
  `cal_stream.py:102`). It does not count them (section 4).
- **#382**: `inspect_ms` judged WEIGHT_SPECTRUM on row 0 alone
  (`_cell_defined`). A column written on every row but row 0 counted as
  absent (WEIGHT read, the spectrum dropped without a word); one written on
  row 0 only counted as present. Reproduced on W2's MS with a
  StandardStMan WEIGHT_SPECTRUM written on some rows only (core table
  writer, no casacure): no refusal on main.

## 2. The reference tools

- **WSClean 3.6** (Debian source `wsclean_3.6.orig.tar.bz2`, sha256
  f7db476b34ab731bbd0a194e61447ee26b1e506fcb8ddaa1b53920bb580afe5d7,
  unpacked in WSL `~/Github/rang/outputs/wsclean-3.6-1-source-20261029`):
  - DATA: `external/schaapcommon/src/reordering/reordering.cc`,
    `ExtractWeights` (from line 324): a cell's weight is
    `*weight_ptr * 4` when it is unflagged and `IsCFinite(*data_ptr)`, else
    0; for Stokes I `std::min` of the two hands. Non-finite visibilities are
    skipped (weight 0), not counted, not reported.
  - Weights: the same function multiplies the weight unchecked; no
    `isfinite` on weights in `msproviders/` or the reordering code.
  - UVW: no finiteness check found in `msproviders/`, `gridding/` or the
    reordering code (`grep isfinite`).
  - WEIGHT_SPECTRUM: `msproviders/msprovider.cpp:249-268`,
    `OpenWeightSpectrumColumn`: used when `isDefined(0)`, else a warning and
    WEIGHT. Row 0 alone, as gemclean's `weight_spectrum_of`.
- **CASA** (C1 mirror `dic-case-studies/casa6` 9269a52, 64 files, WSL
  `~/Github/rang/outputs/c1-sources-20261105/casa6-mirror`): the only NaN
  rule found is flagdata's `clip` mode, which "will always flag the NaN/Inf
  data" (`casatasks/xml/flagdata.xml:589-591`) and counts them
  (`FlagAgentBase.cc:1851-1872`, `chunkNaNs_p`). That is an explicit flagging
  task, not ingest. The solver files in the mirror (`SolveDataBuffer.cc`,
  `VisCalSolver2.cc`) have no finiteness test. What CASA's imager or
  calibrater does with NaN data, weights or UVW at read time is **not
  established** in the mirror and no CASA run in this repository records it;
  the issue's "as CASA treats NaN" is unverified.

## 3. What rang does now

- gemclean's reader, every path (in memory, `-reorder`, several
  polarisations in one pass, the MSv4 source):
  - a selected row with a non-finite UVW is flagged: FLAG_ROW set, uvw 0,
    visibilities and weights 0;
  - an unflagged weight (WEIGHT_SPECTRUM, or WEIGHT broadcast) that is not
    finite is set to 0 and its cell flagged, in a copy of that row only;
  - non-finite DATA keeps WSClean's weight 0;
  - the rows and cells are counted (`StokesI::nonfinite`; `nonfinite` in
    `gemclean_inputs`' dict) and gemclean prints
    `warning: <ms>: N rows with non-finite UVW flagged, D unflagged DATA cells and W unflagged weights that are not finite weighted 0 (issue #381)`.
  Flagging with a counted warning is rang's own rule, the brief's preference
  over aborting: neither reference refuses (WSClean skips non-finite data
  silently and checks nothing else). It departs from the issue's proposal
  to refuse non-finite UVW. Negative weights (in the issue, not in the
  brief) are left as they are: WSClean uses them as given and ESO137-type
  data carry non-positive weights.
- `inspect_ms` (every rang-core command): WEIGHT_SPECTRUM is read on row 0,
  the first and last row of each data description and 16 rows spread over
  the MS. All of the DATA shape: used. None written: absent, WEIGHT read
  (WSClean's fallback, task W6). A mix or a cell of another shape: refused,
  naming the rows. gemclean run alone keeps WSClean's row-0 rule.
  `applycal` decides on the column's declaration (`applycal.py:797`); on a
  mixed column `inspect_ms` now refuses first in `rang-core run`.

## 4. Checks

- Tests: `core/src/gemclean/input.rs`
  `non_finite_uvw_and_weights_are_flagged_and_counted` (every read path,
  other rows and cells bit-identical to the clean MS's);
  `tests/test_w4_unsupported.py` `test_non_finite_uvw_and_weights_reach_gemclean_flagged`
  and `test_weight_spectrum_defined_on_some_rows_is_refused`. Both Python
  tests fail on main (KeyError `nonfinite`; "DID NOT RAISE Refused").
- Fixtures without such values: unchanged. Gain-hash and output-hash gates
  pass with unchanged references (quick check, `research/tool-timings.md`).
- Speed: section 5.

## 5. Read speed (cut timing, shared host)

On a copy of stop28 h5.ms (1,814,400 rows, 8 channels, 14.5 M
visibilities, WEIGHT_SPECTRUM; copied to `~/Build/tmp`, removed after),
host glacier, shared `heavy_lock.py run --slots 6` hold during owner
daytime use, so **cut timings on a shared host**:

- gemclean `-size 1024 1024 -scale 2asec -niter 0 -j 6
  -no-update-model-required`, main b9ca196a's binary and the branch's, 7
  interleaved pairs: read 0.33 / 0.34 s main (min / median), 0.32 / 0.34 s
  branch; wall 2.03 / 2.04 s and 2.02 / 2.05 s. No change measurable. Every
  FITS (dirty, image, model, psf, residual) byte-identical between the arms,
  weight sum 122773.479655 both.
- `inspect_ms`, 7 calls per process, two processes per arm alternated:
  min 0.843-0.856 s main, 0.858 s branch (median 0.858-0.866 / 0.870-0.879
  s), about +0.01 s for the 18 extra WEIGHT_SPECTRUM cell reads.

## 6. Open, for the coordinator

- The solves' `finite_cells` flags non-finite cells without counting them;
  a count in the calibrate summary needs the counts carried back from the
  spool's tasks.
- The Python gridders (`grid.rs`, `wgridder.rs` through `core_imaging`,
  used by campaigns and research tools, not by `rang-core run`) still take
  NaN uvw (audit row 17).
- Negative weights: no rule in rang or WSClean.

## Addendum 2026-12-12: issue #507 (branch `numerics-507`)

Engineering and correctness again (ordinary checks). The three items left
open in section 6. Every new test in `tests/test_numerics_507.py` was run
first against main's code and extension (d9c99fe2) and failed for the
reason it tests: `KeyError: 'nonfinite_cells'` (gain, delay, polarisation
solves and the chain), `assert 0 == 132` (summary count), `DID NOT RAISE
ValueError` (wstack, `vis2dirty`), `'too many w planes'` instead of the
refusal (wgrid with an infinite w), and the reader test without the flag.

### 1. Calibrate counts the cells it flags

- `cal_gain.finite_cells_counted` is `finite_cells` plus the number of
  elements (row, channel, correlation) it flagged that were not flagged
  before, FLAG_ROW rows and autocorrelations left out (the kernels skip
  them). `finite_cells` keeps its 4-tuple and its parallel all-finite fast
  path.
- The count travels with each solve's result, not in a global counter: a
  chunked solve runs the kernel twice per chunk (the replay's trace pass and
  pass 2) and chunk tasks run in other processes. Only non-trace calls
  count: `_kernel`'s dict (summed by `_assemble`), the streamed solve
  (`cal_stream._cells`, once per block), `cal_delay.solve` (summed over
  chunks in `_solve_field`, `replayed_kept` included), and the KCROSS, Xf
  and Df solves through `cal_pol._flat` (summed over their chunks). It lands
  in the solution's `settings["nonfinite_cells"]` only when above 0.
- `cal_chain.run`: each field's solution record, the step
  (`nonfinite_cells`, `warnings`) and a log line
  `warning: <type> <name>: N unflagged data, model or weight cells ...
  (issue #507)`; F through `cal_fluxscale.bootstrap` (`record["rang"]`).
  The calibrate stage's `summary.json` gets the total and the warnings.
  Finite data: no new key anywhere.
- Test on C2e's calibrator MS with NaN in 3 % of CAL's unflagged
  cross-correlation cells (132 elements): K and G count 132, whole and in
  chunks of 40 rows (K and G per integration, B in channel chunks); B
  counts 84 both ways, because G's per-integration solutions on the
  4-antenna array are partly flagged and the pre-apply flags those cells
  first. Clean MS: no key.
- Not counted: the non-chain `complex` terms (`solve_partitions`,
  `solve.rs`, which skips non-finite cells itself without `finite_cells`),
  and selfcal's summary (its solves carry the count in their settings but
  the selfcal summary does not report it).

### 2. NaN uvw in the Python gridders: refuse, and flag at the reader

Measured on main first (`core_grid.invert`, 40 rows, 32 x 32): a NaN-uvw
row with zero weight gives the same image, bit for bit, as the same row
with uvw 0, in both gridders; with weight, wstack returns a finite image
with the row's weight in a wrong cell, wgrid an image of NaN, and
`dirty2vis` NaN visibilities for that row.

Choice: the array entry points refuse, the MS reader flags. gemclean's rule
(#381) is a reader rule: the reader flags the row before anything is
gridded, and gemclean's gridders never see it. The Python gridders take
arrays from a caller that did its own reading and have no flags to set
(`dirty2vis` may have no weights at all), so silently zeroing there would
hide a caller's reader bug; a clear error does not. A row without weight is
never gridded, so it stays accepted (refusing it would break a valid call
that works today). So:

- `core_wgridder.check_uvw(uvw, *weights)`: `ValueError` naming the number
  of rows and the first when a non-finite uvw row is nonzero in some channel
  of every given weight, imaging weight or mask. Called by `core_grid.invert`
  before the gridder and device branch (wstack and wgrid, CPU and GPU agree)
  and by `core_wgridder`'s `_gridding` (`vis2dirty`, `dirty_psf`,
  `fits_image`) and `dirty2vis`. Cost: one `isfinite` over uvw when all is
  finite.
- `core_imaging.read_ms_inputs` (the archived-replay reader) applies
  gemclean's rule: the row is left out of `rows` (so out of the Briggs grid
  too), its UVW and WEIGHT_SPECTRUM 0, counted in `nonfinite_uvw_rows` with
  a `UserWarning`. Other callers of the gridders (campaigns, light curves,
  the notebook helpers) read their own arrays and now get the refusal.
- Still open from audit row 17: non-finite frequencies and pixel scale.

### 3. Negative weights: recorded, no rule

Read in the source copies of section 2 (WSL, read only):

- WSClean 3.6: weights are used as given. `ExtractWeights`
  (`reordering.cc` from line 324) multiplies them by 4 with no sign test;
  `MsGridderData::ApplyWeights` (`gridding/msgridderdata.h` 755-790) tests
  `cumWeight != 0.0` only; `ImageWeights::Grid` (`structures/imageweights.cpp`
  75-112) grids them as read; `msprovidercollection.cpp` tests
  `*weightPtr != 0.0`. The only `> 0` tests are on a primary-beam MS weight
  (`structures/primarybeam.cpp` 555, 565).
- CASA (C1 mirror, solver side only; the imager is not in the mirror):
  `VisCalSolver2` (the G and B solver) skips cells with `wt <= 0` in
  `chiSquare2` (612), `RMSThresh` (729) and `accGradHess2` (859), and
  `SolveDataBuffer::Ok` needs a positive unflagged weight sum (139). `KJones`
  scales the visibilities by the weights as given before its FFT (`vC*=wt`,
  254-259), and `FringeJones` prints "Negative weight" and uses it (344).
- rang: gemclean uses them as given, as WSClean. The diagonal solve
  (`diag.rs`, QuartiCal's kernel) uses them as given in its iterations,
  while its CASA statistics (chi^2, SNR, errors; `diag.rs` 1264) and the
  delay kernels' statistics (`delay.rs` 1137, `delay_offset.rs` 1325) skip
  `w <= 0`; `solve::data_flags` treats only `w == 0` as no weight.

Decision: no rule. For imaging rang already matches WSClean. For
calibration there is no single reference rule (CASA's G and B solver skips
them, its K and fringe solves use them), and CASA's imager is not in the
mirror. Making G and B skip them would need either `finite_cells` to flag
`w < 0` for the CASA-rule solves only or a kernel change in `diag.rs`
(another branch's file); left for a decision with a CASA run on data with
negative weights. On valid data (no negative weight) nothing would change
either way.

### Checks

Quick check, gain-hash and output-hash gates with unchanged references:
`research/tool-timings.md`. Cut timing not needed: the solves' added work
is the count inside the non-finite branch only (finite data take the same
fast path), and the gridders' one `isfinite` over uvw.
