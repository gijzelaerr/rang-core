# Calibration limits after #427: issue #501

2026-12-11, branch `cal-limits-501` from origin/main 076f1a4a, host glacier
(nash unreachable). Engineering correctness fix, no science claim; follows
`research/cal-fixes-427-431.md`.

## 1. `solve_dd`'s absolute determinant limit

**Reproduced.** `cal::diag_dd::tests::the_weights_scale_leaves_the_solution`
(the DD sim, 3 directions, weights times 2^-39, 2^-100 and 2^40 against the
unit-weight solve; Jacobi `diag_complex`, Gauss-Seidel and `phase` with
either `phase_last_direction_gain`) failed on 076f1a4a: at 2^-39 every
`diag_complex` DD gain stayed at 1 (`DET_LIMIT` 1e-6, absolute, line 102,
used in `update_complex` at line 593).

**Fix.** As #427 for `diag`: each DD gain (antenna, direction) has
`wscale`, the largest `w |m_d|^2` of the parallel hands of its unflagged
cells, `m_d` the model of its own direction (its term of direction d's `J^H
J` at unit gains; `cell_wscale` in `interval_cells`). `update_complex` uses
`diag::det_limit(wscale)` (`1e-6 * s^2` for `0 < s < 1`, QuartiCal's `1e-6`
otherwise), plus `diag`'s `det <= 0` guard. Jacobi and Gauss-Seidel both.

## 3. The `phase` kernels' CG threshold (checked as asked)

- `diag` (DI) `phase`: `cal::diag::tests::the_weights_scale_leaves_the_solution`
  already passes for `phase` at 2^-39, 2^-100, 2^40 and 2.3e-12 (bit for bit
  for the powers of two). Not changed.
- `diag_dd` `phase`: the same test changed the gains at 2^-39 in their last
  bits (about 1e-16; flags and iterations equal): `r^T r` scales with the
  weights squared, so the absolute `CG_TOLERANCE` (1e-30) stopped the second
  CG step at small scales where it ran at unit scale. Fixed the same way:
  threshold `1e-30 * s^2` for `0 < s < 1`, QuartiCal's otherwise. Now bit for
  bit at 2^-39 and 2^-100; at 2^40 (scale above 1, threshold unchanged) the
  gains differ by at most 3.1e-16, which the test allows for `phase` above a
  scale of 1 only. Scaling the threshold above 1 too would change ordinary
  solves and was not done.

## 2. Zero-Hessian SNR

**CASA's behaviour** (C1 mirror `dic-case-studies/casa6` 9269a52, 2023-01-18,
older than the oracle 6.7.6.14, so [M]; WSL
`~/Github/rang/outputs/c1-sources-20261105/casa6-mirror/casatools/src/code/synthesis/MeasurementComponents/`):

- `VisCalSolver2.cc` 509-510: the solver's `parOK()` and `parErr()` reference
  the calibrater's `solveParOK()` and `solveParErr()`.
- `VisCalSolver2::solveGradHess` (900-927): `parOK = False` for a parameter
  with `hess == 0`.
- `VisCalSolver2::getErrors` (1049-1061): `nDOF = max(2 (nWt - ntrue(parOK)),
  1)`, `err = 1/sqrt(hess/k2/2)` only where `hess > 0`, else 0.
- `SolvableVisCal::formSolveSNR` (4034-4051): SNR 0 for a parameter not OK;
  for an OK one, `|par|/err`, or 9999999 when `err` is 0 (a perfect fit).
- `SolvableVisCal::applySNRThreshold` (4053-): `parOK = SNR > minSNR`.

So a zero-Hessian parameter has SNR 0 and is flagged by any `minsnr >= 0`; the
9999999 sentinel is for `err == 0` with `hess > 0` only.

**Fix.** `diag::solution_statistics`: a hand of an unflagged gain with `hess
== 0` gets SNR 0 and error 0 (was 9999999) and is left out of `nParOK`
(rang counted every hand of an unflagged gain); `err == 0` with `hess > 0`
keeps 9999999. Test `cal::diag::tests::a_zero_hessian_hand_has_snr_zero`
(antenna 2's XX model zeroed; its SNR and error 0, the others finite, and
antenna 0's error from `k2 = chi2 / (2 (nWt - 9))`). Through `cal_gain`'s
`casa_rules` (`snr > minsnr`) such a hand is now flagged, as in CASA.

This is the outcome #427 withdrew for the kernel flag (an empty selfcal model
flagging the whole target). It does not recur here:
`tests/test_e5_decisions.py::test_a_run_without_run_stages_runs_the_whole_chain`
and the output-hash gate's Sp and Sd rounds pass unchanged (the selfcal solves
do not go through `cal_gain`'s `casa_rules` SNR threshold).

## Checks

`python tools/check_all.py --quick` on 60b6c024 (host glacier, inside
`heavy_lock.py run --slots 6 --mem 12`, fresh worktree): PASS in 1,354 s (Linux
leg 86 s). Rust core 434 passed, pytest 2,642 passed / 174 skipped, gain-hash
gate PASS and output-hash gate PASS with references unchanged. Log
`outputs/check/20261211T191343Z-quick.log` in the worktree. The oracle and
archive gates of the full check are left to the coordinator's merge check.
