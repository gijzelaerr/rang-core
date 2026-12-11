# Calibration correctness fixes #427 and #431

2026-12-11, branch `cal-fixes-427-431`, host glacier (nash unreachable).
Engineering correctness fixes, no science claim: results change only where the
old behaviour was wrong (tiny weights, unsolvable gains, a crash).

## #427: G (`calmode='ap'`) returned unit gains, unflagged, on tiny weights

**Cause.** `core/src/cal/diag.rs`, `update_complex` (QuartiCal 0.2.7's
non-generalised `invert`): an update of zero where `det(J^H J).re < 1e-6`
(`DET_LIMIT`), an absolute limit. `J^H J` scales with the weights, so on LOFAR's
raw weights (about 2.3e-12, `research/lofar-l0.md` section 8) every gain got a
zero update, the divergence ladder saw no change and called it converged, and
the solve returned unit gains, unflagged (`converged_fraction` 1.0 after 3
iterations). The SNR statistic (`solution_statistics`) is scale-free, so
`minsnr` did not catch it.

**Reproduced.** `cal::diag::tests::the_weights_scale_leaves_the_solution`
(weights times 2^-39, 2^-100, 2^40 and 2.3e-12 against the unit-weight solve,
both kernels) failed on origin/main fb7bc4b0: unit gains at 2^-39.
`tests/test_cal_gain.py::test_the_weights_scale_leaves_the_solution` is the
same through `cal_gain.solve`.

**CASA's behaviour** (read in the C1 mirror `dic-case-studies/casa6`
9269a52, 2023, older than the oracle 6.7.6.14, so [M];
`outputs/c1-sources-20261105/casa6-mirror/casatools/src/code/synthesis/MeasurementComponents/`
in the WSL checkout):

- `VisCalSolver2::accGradHess2` and `chiSquare2` use a datum only when
  `wt > 0.0`; `hess += wt |dR|^2`, `grad += wt R conj(dR)`.
- `VisCalSolver2::solveGradHess`: `dpar = grad / hess / 2` for every OK
  parameter with `hess != 0`; only `hess == 0` sets `parOK = False`. No
  absolute limit, so the step is invariant to a constant weight scale.
- `VisCalSolver2::getErrors`: `err = 1/sqrt(hess/k2/2)` with `k2 = chi2/nDOF`
  (scale-free); `SolvableVisCal::formSolveSNR`: SNR 0 for a parameter not OK,
  9999999 when the error is 0; `applySNRThreshold` keeps `SNR > minsnr`.
- `SolvableVisCal::verifyConstraints` (`minblperant`): a baseline counts when
  its summed weight is `> 0.0`; scale-free too.

So CASA solves tiny-weight data as it solves unit weights, and flags (through
SNR 0) only a parameter with no weighted data. In rang a cell with a zero
parallel-hand weight is already dropped from the solve (`solve::data_flags`),
so a gain without weighted data is already flagged by `init_flags`; no rang
change was needed for that case.

**Fix.** The limit is relative to the gain's scale when that is below 1:
`det_limit(wscale) = 1e-6 * wscale^2` for `0 < wscale < 1`, QuartiCal's `1e-6`
otherwise. `wscale` is the largest `w |m|^2` over the parallel hands of the
gain's unflagged cells (positive and finite), each cell's term of `J^H J` at unit
gains (`interval_cells`; `note_wscale` in `diag_stream`, so the streamed solve
stays the whole solve's bit for bit). So neither tiny weights nor a faint model
leave the gains at 1, and a scale of 1 or more keeps QuartiCal's comparison
unchanged. A power-of-two weight scale now gives the unit-weight solution bit
for bit (every sum scales exactly), for `diag_complex` and `phase`.

**A test that relied on the bug.** `tests/test_cal_bandpass.py::test_minsnr_is_per_channel`
made one channel "without signal-to-noise" by setting its weights to 1e-8; it
passed only because the absolute limit left that channel's gains at 1 (bad fit,
low SNR). With the fix the channel solves as the others (SNR is scale-free in
CASA and rang), so the test now adds noise 1e3 times the signal to that channel
and uses `minsnr=10` (its fitted gains reach SNR 3.5 by fitting the noise,
channel 8's are above 48).

**The issue's "flag rather than return unit gains": tried and withdrawn.** A
first version also flagged every live `diag_complex` gain whose `J^H J` never
passed the limit. The quick check failed
`tests/test_e5_decisions.py::test_a_run_without_run_stages_runs_the_whole_chain`:
its selfcal images have 0 clean components, so the Sp solve sees a zero model,
every TGT gain was flagged, all TGT data with it, and the final gemclean refused
(weight sum 0). Before, such a solve returned unit gains, a no-op. CASA flags a
zero-Hessian parameter (`solveGradHess`), so the flag is CASA's rule, but in
rang's pipeline it turns an empty selfcal model into a fully flagged target. It
is not shipped. With the `w |m|^2` scale the only gains still left at 1 have no
signal in `J^H J` (zero model, or a determinant far below the cells' own scale).
A pipeline-level refusal of selfcal on an empty model is the better route; for the
coordinator to file.

*Addendum 2026-12-11, issue #502 (filed from this note):* selfcal now checks
each round's model images before the model step (`core_model.empty_model`:
every `<name>-model.fits` / `<name>-000k-model.fits` all zero). On an empty
model it skips the solve, logs a warning, lists it in the selfcal summary's
`warnings` and records the round as `skipped: "empty model"` with
`gains_from`. It does not fail the stage: selfcal reports gemclean's stop
rather than acting on it, `rounds` is a fixed count and CARACal's aimfast
stop is not ported, and E5-28 (`test_a_run_without_run_stages_runs_the_whole_chain`)
is about the whole chain running, not the no-op. The round still applies the
last solved round's gains (unit gains when none), so a first empty round
leaves the output column as the old unit-gain solve did and a later one keeps
the earlier correction. E5-28 keeps its assertions and now also checks that
every round was skipped; `tests/test_selfcal_empty_model.py` covers an empty
model, a non-empty one and an empty second round.

**Not changed, for the coordinator.**

- `core/src/cal/diag_dd.rs` (`solve_dd`, DD facets) has the same absolute
  `DET_LIMIT` (line 102, used at line 593); it is not fixed here.
- The `phase` kernel's `CG_TOLERANCE` (1e-30 on `r^T r`) is absolute too; the
  scale test passes for `phase` at 2^-100..2^40, so it was left alone.
- `solution_statistics` gives SNR 9999999 for a live hand with a zero Hessian
  where CASA gives 0 (not OK). Not reachable through zero weights (the kernel
  drops a cell with a zero parallel-hand weight, `solve::data_flags`, so such a
  gain is already flagged by `init_flags`); reachable with a zero model.

## #431: `solver_flags` with a second B after A failed in `solution_times`

**Cause.** `python/rang/solver_flags.py`, `rounds`: `extra` started as `None`
and was set only by a re-solve. When the first flag pass added nothing (B2 after
the A step, whose flags already cover what the pass would find), there was no
re-solve, `rounds` returned `extra = None`, and both callers
(`cal_bandpass.bandpass` line 265, `cal_gain.gaincal` line 1320) replaced their
row weights with it; `solution_times` then failed on `row_w[rows]`. Not the
issue's guess (a pass flagging every cell).

**Fix.** `rounds(..., extra=None)` takes the first solve's extra and returns
it when no pass re-solves; both callers pass `extra=row_w`. Tests:
`test_rounds_keep_the_first_extra_when_no_pass_adds` and
`test_a_second_b_after_a_with_solver_flags_solves` (the issue's chain on
`calibrator_ms(seed=78)`), in `tests/test_solver_flags.py`.

## Checks

See the hand-back and `research/tool-timings.md` for the quick check and the
gain-hash and output-hash gates on this branch.
