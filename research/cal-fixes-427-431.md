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

**Fix.**

1. The limit is relative to the gain's weight scale when that is below 1:
   `det_limit(wscale) = 1e-6 * wscale^2` for `0 < wscale < 1`, QuartiCal's
   `1e-6` otherwise. `wscale` is the largest positive finite parallel-hand
   weight of the gain's unflagged cells (`interval_cells`; `note_wscale` in
   `diag_stream`, so the streamed solve stays the whole solve's bit for bit).
   With weights of 1 or more the comparison is QuartiCal's unchanged. A
   power-of-two weight scale now gives the unit-weight solution bit for bit
   (every sum scales exactly), for `diag_complex` and `phase`.
2. A live `diag_complex` gain whose `J^H J` never passed the limit in any
   iteration up to the stopping one is flagged at the end (`finish`) instead
   of returned as an unflagged unit gain. QuartiCal returns it unflagged; this
   is a deliberate departure, in both `casa_rules` modes. Test: a model and data
   of 1e-5 at unit weights (`a_gain_never_solved_is_flagged`, Rust and Python).

**Not changed, for the coordinator.**

- `core/src/cal/diag_dd.rs` (`solve_dd`, DD facets) has the same absolute
  `DET_LIMIT` (line 102, used at line 593); it is not fixed here.
- The limit still does not follow the model's amplitude: a very faint model at
  unit weights falls below it. Such gains are now flagged, not solved. CASA
  would solve them.
- The `phase` kernel's `CG_TOLERANCE` (1e-30 on `r^T r`) is absolute too; the
  scale test passes for `phase` at 2^-100..2^40, so it was left alone.
- The reported `converged_fraction` still counts never-solved gains as
  converged during the iterations (the stop test is unchanged).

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
