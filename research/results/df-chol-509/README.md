# df-chol-509: the Df solve's factorisation and accumulation, same bits

Branch `df-chol-509`, 2026-12-12, host glacier (Ryzen 7 7700X, 8 cores / 16
threads, L2 1 MB per core, L3 32 MB). Issue #509, the follow-up of #485
(`research/results/df-solve-485/README.md`). An engineering change: no
frozen proposal note, but the rule below is committed before any timing.

## Rule (committed before measuring)

**Results.** Every output of `leakage::solve` is to stay **bit-identical**
to main (ecf22ab2): `d`, the flags, `chi2`, `neq`, `npar`, `gauge_antenna`,
and also `var_re` and `var_im`. #485's frozen tolerance would let the
variances move by 1e-12 relative; this change does not plan to use it, and
a variance that differs in any bit is reported as such (it would mean an
operation was reordered). The forms allowed:

- Cholesky: each entry `(i, j)` of `L` receives its subtractions
  `l_ik * l_jk` in ascending `k`, one rounded multiply and one rounded
  subtract each (no fused multiply-add, no partial sums), then one division
  by the same `l_jj`; the pivot test fails at the same column.
- Accumulation: each entry of the normal matrix, of the right-hand side and
  `y'Wy` receives the same addends `(w * c_i) * c_j` in the same order
  (row, hand, real then imaginary equation).

Checks: unit tests against the pre-#509 code kept as a test-only reference
(`L` at n = 8, 64, 254 and on a matrix that is not positive definite; the
whole `Solution` with flags, `minblperant` eliminations, gauge on and off,
several intervals, baselines in either antenna order), and the bench's
output hash, which must equal #485's (`t485.log`: 1 x 4,096
`0f866ee863241a59`, 4 x 1,024 `734516f3c3ea7c29`, 16 x 256
`570d78c90f45787d`) on every case, with `cmp485.py` reporting 100 % of the
variances bit-equal.

**Timing.** #485's synthetic bench (`b485.py`, here `b509.py`: the same
problem and seed, the extension loaded from a given file): 64 antennas,
n = 254, one interval of 1 x 4,096, 4 x 1,024 and 16 x 256 dumps x
channels, `RAYON_NUM_THREADS=4`. Baseline: the extension built in this
worktree at ecf22ab2 before any edit, copied aside; branch: the extension
at the measured commit, copied aside. Three interleaved invocations per arm
of three runs each, the whole script under one exclusive
`heavy_lock.py run -- <cmd>` after 21:00. Cut timings on a synthetic
problem, not a gate run.

- A case is **faster** when all three branch invocation medians are below
  all three baseline medians and the median of medians falls by at least
  5 %; **slower** by the mirror rule.
- The change ships if at least one case is faster and none is slower.
  Otherwise it is recorded as null and the code reverted.
- A piece tried on the way (prefetch, tiles, gathers) is kept only if it
  passes the same rule against the branch without it, measured the same
  way under the shared lock while developing and confirmed in the final
  exclusive run by the whole-branch comparison; pieces that fail are
  recorded with their numbers.

Per-baseline sufficient statistics reorder the sums: not built here, a
proposal section only.
