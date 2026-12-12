# df-solve-485: the Df solve's diagonal of N^-1 by forward substitution

Branch `df-solve-485`, 2026-12-12, host glacier (16 threads). Issue #485
comes from Antigravity's audit (`outputs/agent-mail/from-antigravity.md`,
2026-12-10T07:38, item 2); credit for finding it is the audit's. An
engineering change: no frozen proposal note, but because goal 1 changes the
order of floating-point operations in the error estimates, the tolerance
below is written and committed before any comparison is run.

## Frozen tolerance (committed before measuring)

Old path: `diag(N^-1)_i` as component `i` of `cholesky_solve(L, e_i)`
(forward and backward substitution, n solves). New path: `|L^-1 e_i|^2`,
forward substitution on rows `i..n` only.

- `d`, `chi2`, `neq`, `npar`, `gauge_antenna` and the kernel's flags:
  **bit-identical** (goal 1 does not touch them; equality, not tolerance).
- `var_re`, `var_im`: per element `|new - old| <= 1e-12 * |old|`; an exact
  0 (the gauge antenna's `d_x`, unsolved antennas) must stay exactly 0.
- Unit tests on SPD matrices `B B^T + n I` (well conditioned, `B` from the
  module's LCG) of n = 8, 64 and 254: the same per-element relative 1e-12.
- After `_df_finish` (Python): the SNR flags equal, `err` within relative
  1e-12.
- A miss is reported as a miss; the tolerance is not loosened after the fact.

Goal 2 (tiled accumulation) ships only if `d`, `chi2` and `var` are
bit-identical to goal 1's path.
