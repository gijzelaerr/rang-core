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

## Claims checked in the code

- **diag(N^-1) by n full solves: true.** `solve_channel` took each diagonal
  entry of `N^-1` as component `i` of a full `cholesky_solve(L, e_i)`
  (forward and backward substitution, about `n^3` multiply-adds for all `i`),
  with `n = 4 * nant - 2 = 254` for 64 antennas and the gauge fixed. The
  factorisation itself is about `n^3 / 6`.
- **Strided rows and scatter-adds: true as described**, but see goal 2: the
  per-baseline sufficient statistics the audit proposes change the order of
  the sums whenever a baseline has more than one row in an interval (any Df
  with `solint` longer than one dump), so they cannot be bit-identical.
- **3-6x on Df: in range for one dump per interval** (4.8x below), less with
  more dumps, where accumulation, which neither change touches, takes over.

## Goal 1: forward substitution only (shipped)

`inverse_diagonal` (`core/src/cal/leakage.rs`): `diag(N^-1)_i = |L^-1 e_i|^2`;
`L^-1 e_i` is zero above row `i`, so each column takes forward substitution on
rows `i..n` only (about `n^3 / 6` in all). It runs as an axpy over a
transposed copy of `L` (contiguous, vectorises) with the same operation per
entry, in the same order, as `cholesky_solve`'s forward pass; the squares are
summed in row order. The solution `x` still comes from `cholesky_solve`, so
`d` and `chi2` do not change at all.

**Against the frozen tolerance: PASS everywhere, with about three orders of
magnitude to spare.**

| check | worst relative difference in var | other outputs |
| --- | --- | --- |
| unit, SPD `B B^T + n I`, n = 8 / 64 / 254 | 2.3e-16 / 9.5e-16 / 1.9e-15 | - |
| unit, Df on 64 antennas x 3 channels, random weights, 5 % flagged (n = 254) | 1.3e-15 | `d`, flags, `chi2`, `neq`, `npar`, gauge bit-identical |
| bench, 1 dump x 4,096 channels (520,192 variances) | 2.2e-15 | hash of `d`, flags, `chi2`, `neq`, `npar`, gauge equal; `err` 1.3e-15; SNR flags equal |
| bench, 4 dumps x 1,024 channels | 2.1e-15 | as above; `err` 1.1e-15 |
| bench, 16 dumps x 256 channels | 1.9e-15 | as above; `err` 9.6e-16 |

About 27 % of the variances keep every bit, the rest move in the last one or
two. The errors (`err = sqrt(reduced chi2 * (var_re + var_im) / 2)`) and
SNRs reported by `rang.cal_pol.df` therefore move by at most about 1e-15
relative; the `minsnr` flags were equal on every case here, though a value
within 1e-15 of the threshold could flip.

**Timing (synthetic cut, not a gate run).** `b485.py`: `rang._core.cal_df_solve`
on a MeerKAT-shaped synthetic problem, 64 antennas (2,016 baselines),
unpolarised model with the gauge fixed (n = 254), weights uniform in
[0.5, 1.5], 5 % of correlations flagged, one interval of NT dumps x NCH
channels, `RAYON_NUM_THREADS=4`; main's extension (main checkout,
`python/rang/_core.pyd` built 2026-12-12 11:13, after the last change to
`leakage.rs` on 2026-11-12; mtime unchanged before and after the runs) and
the branch's (0bae4403), interleaved 3 invocations x 3 runs each
(`run485.sh`, `t485.log`), under the shared heavy lock (`--slots 4 --mem 8`)
in the owner's daytime use of glacier. Medians of the three per-invocation
medians:

| NT x NCH (rows per channel) | main | branch | change |
| --- | --- | --- | --- |
| 1 x 4,096 (2,016) | 14.41 s | 3.03 s | -79 % (4.8x) |
| 4 x 1,024 (8,064) | 3.94 s | 1.19 s | -70 % (3.3x) |
| 16 x 256 (32,256) | 1.35 s | 0.74 s | -45 % (1.8x) |

Per channel (wall at 4 threads) the three points fit `t = A * rows + C`:
main `C` = 3.40 ms, `A` = 54-59 ns; branch `C` = 0.60 ms, `A` = 70 ns (the
slopes are the accumulation and the two row passes, untouched; their
difference is host noise). The per-channel solve is 5.7x faster;
accumulation equals the solve at about 8,500 rows, about four dumps of 64
antennas, so a Df over a whole scan (`solint='inf'`, the default) is
dominated by accumulation and gains less than the table's first row.
Exclusive timings (after 21:00) not taken.

## Goal 2: tiled accumulation (measured, null, not shipped)

The bit-identical form of tiling keeps, for every channel, the same sequence
of adds into its own normal equations: rows outer, a tile of channels inner,
one matrix per channel. The audit's per-baseline sufficient statistics
reorder the sums for any interval with more than one dump, so they were not
tried (they would need a written tolerance, outside this brief).

Prototype (`tile16-prototype.patch`, on top of 0bae4403): 16 channels per
task, the `minblperant` passes and the accumulation read a row's 16 cells
together; a unit test (`tiled_solve_has_the_per_channel_bits`: 12 antennas,
37 channels, two intervals, 30 % flagged, `minblperant` dropping antennas,
gauge on and off, both diagonal paths) and the bench's hashes and `.npz`
outputs confirmed **bit-identical** to the per-channel solve. Timed against
goal 1 alone (`run485t.sh`, `t485t.log`, same protocol):

| NT x NCH | goal 1 | goal 1 + tiles | change |
| --- | --- | --- | --- |
| 1 x 4,096 | 2.66 s | 3.11 s | +17 % |
| 4 x 1,024 | 0.90 s | 1.28 s | +43 % |
| 16 x 256 | 0.53 s | 1.03 s | +95 % |

Slower everywhere, more so as rows grow: 16 matrices of 516 KB (8.3 MB per
task) no longer stay in L2 under the scatter-adds, which costs more than the
strided cell reads save. **Null; reverted.** The goal-1 arm here ran faster
than in the first table (0.53 against 0.74 s at 16 x 256): host load varies
during the day, and only the interleaved pairs within one table compare.

## Checks

- `cargo test --release --lib cal::leakage`: 6 passed (7 with the prototype).
- `python tools/check_all.py --quick` on 0bae4403 under
  `heavy_lock.py run --slots 4 --mem 8`: PASS in 1,987 s (cold build, Linux
  leg 150 s): Rust 441 core tests, pytest 2,665 passed / 174 skipped,
  gain-hash gate PASS (no Df in it: `solve_complex` only), output-hash gate
  PASS (A1 small has K, G, B, F, Gsec, no Df). No reference changed.
- CI on 0bae4403: `tests` and `docs` green.

## For the coordinator

- Ready to merge on the quick check; the full local check (oracles) was not
  run by this session. Close #485 with the first timing table and the null
  for tiling.
- Exclusive (after 21:00) timings not taken; the tables are shared-lock cut
  timings.
- Df errors and SNRs move by about 1e-15 relative. No gate hashes a Df
  table, but any archived hash over Df error or SNR columns (dev-bench
  `bench.json` on nash, if a stage hashes them) may move in the last bits.
- Candidate issues: (1) with goal 1 the Cholesky factorisation (`n^3 / 6`,
  scalar dot products) is now the larger part of the solve; a blocked or
  axpy-form factorisation that keeps the bits, or a tolerance-gated faster
  one, is the next step. (2) For `solint='inf'` Df the accumulation
  dominates; per-baseline sufficient statistics would cut it by the number
  of dumps but reorder sums, so they need a written tolerance like this
  change's.
