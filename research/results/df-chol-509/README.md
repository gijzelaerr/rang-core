# df-chol-509: the Df solve's factorisation and accumulation, same bits

Branch `df-chol-509`, 2026-12-12 and 13, host glacier (Ryzen 7 7700X, 8 cores / 16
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

## What changed (`core/src/cal/leakage.rs`)

Every piece keeps the operations of each number and their order; only the
loops around them differ.

1. **Cholesky, row by row in axpy form.** The dot-product form computed
   `l_ij = (a_ij - sum_k l_ik l_jk) / l_jj` as one chain of dependent
   subtractions per entry (about `n^3 / 6` = 2.7 M of them at n = 254,
   three cycles each). Now, once `l_ik` is known, row `i` has
   `l_ik * l_jk` subtracted for all `j` in `k + 1..=i` in a pass over a
   contiguous copy of column `k`, four steps `k` to a pass. Entry `(i, j)`
   still receives its products in ascending `k`, each a rounded multiply
   and a rounded subtract, then the division by `l_jj`; the passes are
   independent per entry.
2. **`L^T` in the upper triangle.** The factorisation reads the lower
   triangle only and writes column `k` of `L` into row `k` of the upper
   triangle, which `inverse_diagonal` (#485) and both substitutions then
   read as contiguous rows: #485's transposed copy (516 KB per channel) is
   gone. The forward substitution became an axpy per finished unknown (same
   products per entry, ascending); the backward one is the same dot
   product over a contiguous row instead of a strided column.
   `inverse_diagonal` also takes four columns to a pass.
3. **Lower triangle of the normal matrix only.** The upper triangle was
   accumulated (6 of every 16 adds) and never read.
4. **Both equations of a cell per visit.** A cross-hand cell gives a real
   and an imaginary equation over the same four parameters. Each entry
   they touch is now loaded once, receives the real equation's addend and
   then the imaginary one's, and is stored once, where it was loaded and
   stored twice.
5. **Flags and weights of a channel's cells read once** into a mask per
   row, used by the `minblperant` passes and the accumulation.
6. **Prefetch** of a later row's cells (8 rows ahead; `wgridder`'s
   `prefetch`, a hint with no other effect): a channel's cells are a whole
   row of channels apart, which the hardware prefetchers do not follow.
7. **Per-thread buffers** (rayon `map_init`): the matrix, mask and vectors
   are kept between channels.

## Results: bit-identical

- Unit tests, against the pre-#509 solve kept in the test module as
  `reference` (`cargo test --release --lib cal::leakage`, 9 tests and one
  ignored timing test):
  - `cholesky_and_substitutions_keep_every_bit`: `L`, the solve and the
    diagonal at n = 1..13, 64 and 254, with the upper triangle of the
    input set to NaN to show it is not read;
  - `cholesky_fails_where_the_dot_product_form_fails`: negative, zero,
    NaN and infinite pivots, and off-diagonal entries that break a later
    pivot;
  - `solve_keeps_every_bit_of_the_reference_solve`: seven problems (9 to
    64 antennas, two intervals, random weights with zeros and negatives,
    10-48 % of cells and some rows flagged, antennas eliminated by
    `minblperant`, the gauge moving to the next reference antenna,
    baselines in either antenna order, gauge on and off, unpolarised and
    rotating models, factorisations that fail): `d`, flags, `var_re`,
    `var_im`, `chi2`, `neq`, `npar` and the gauge antenna equal in every
    bit.
- Bench: on all three cases every arm's output hash equals #485's
  (`0f866ee863241a59`, `734516f3c3ea7c29`, `570d78c90f45787d`), and
  `cmp485.py` reports 100 % of the variances and errors bit-equal (maximum
  relative difference 0). #485's 1e-12 allowance was not used.
- The gain-hash and output-hash gates hold no Df solve (#485's note), so
  their unchanged references say nothing about this change; the evidence
  is the two items above.

## Timing

**Exclusive cut timings** (`t509.log`; `run509.sh` through `all509.sh`
under one `heavy_lock.py run -- <cmd>`, 2026-12-13 00:07, glacier idle
otherwise; `b509.py`, 4 threads; a synthetic problem, not a gate run).
Baseline: the extension built in this worktree at ecf22ab2 (main) before
any edit; branch: built at c36f3468. Three invocations of three runs per
arm, interleaved; the invocation medians and their median (`sum509.py`):

| dumps x channels (rows per channel) | main | branch | change | rule |
| --- | --- | --- | --- | --- |
| 1 x 4,096 (2,016) | 2.554, 2.540, 2.577: **2.554 s** | 0.695, 0.622, 0.593: **0.622 s** | -75.6 % (4.1x) | faster |
| 4 x 1,024 (8,064) | 0.721, 0.715, 0.726: **0.721 s** | 0.221, 0.206, 0.211: **0.211 s** | -70.7 % (3.4x) | faster |
| 16 x 256 (32,256) | 0.381, 0.386, 0.379: **0.381 s** | 0.140, 0.135, 0.133: **0.135 s** | -64.6 % (2.8x) | faster |

Three cases faster, none slower: **the change ships** under the rule.

*Post hoc, 2026-12-13:* the rule's last clause asks that a piece be kept
only if it passes the bench rule against the branch without it. Only the
prefetch (item 6) was split out that way, below. Items 1-5 and 7 were
kept on the whole-branch result above and on the one-thread timings of
the last two sections, which are indicative and not the rule's protocol;
none of them was measured alone on the bench.

Per channel (wall at 4 threads) that is 0.62, 0.70 and 1.49 ms on main
and 0.152, 0.206 and 0.527 ms on the branch. The points are not on a line:
between the first two a row adds 13 ns on main and 9 ns on the branch,
between the last two 32 and 13 ns (16 dumps of cells no longer stay in
cache between the passes). Extrapolated from the first two, the solve
without rows is 0.60 ms per channel on main (#485 measured 0.60) and 0.13
ms on the branch, 4.5x faster; a row costs 1.5-2.5x less. On the branch
the accumulation equals the solve at about 10,000-15,000 rows, five to
seven dumps of 64 antennas, and is three quarters of the time at 16
dumps: a whole-scan Df is still mostly accumulation.

**Prefetch alone** (item 6; `t509-shared-prefetch.log`, the same protocol
under the shared lock, `--slots 4 --mem 12`, beside other sessions; arms
`nopf` and `pf8` are the branch without and with it, before the last
edits to comments and tests):

| dumps x channels | main | without prefetch | with prefetch | prefetch, by the rule |
| --- | --- | --- | --- | --- |
| 1 x 4,096 | 2.484 s | 0.726 s (0.649-0.788) | 0.664 s (0.610-0.691) | neither (-8.5 %, ranges overlap) |
| 4 x 1,024 | 0.724 s | 0.272 s | 0.214 s | faster (-21 %) |
| 16 x 256 | 0.394 s | 0.243 s | 0.144 s | faster (-41 %) |

Kept: two cases faster, none slower. A shared-lock timing; the exclusive
run above confirms the whole branch, not this split.

**Not tried:** tiles of channels with a gather into compact per-channel
buffers (the bit-identical way to tile without #485's 16 matrices out of
L2). With prefetch the strided reads cost about 23 ns of a row's 50 ns at
64 channels and one thread; a gather could recover part of that at the
price of a copy. A candidate, below.

### Kernels alone (n = 254, one thread, best of 5 x 100; `kernel-variants.rs`)

Indicative only: runs under a shared one-slot lock beside other sessions'
builds, the ranges over two to four runs (x86-64-v3 unless said).
`kernel-variants-x86-64-v3.log` and `kernel-variants-x86-64.log` are the
last run of each build; the first three rows also come from the crate's
ignored test.

| kernel | before | shipped | local build (x86-64-v3) | wheel flags (x86-64) |
| --- | --- | --- | --- | --- |
| Cholesky | dot products | rows, 4 steps per pass | 1,374-1,433 -> 243-254 us | 1,372-1,420 -> 342-356 us |
| diagonal of the inverse | #485's, with its allocation and transposed copy | 4 columns per pass | 356-597 -> 221-230 us | 610-833 -> 335-343 us |
| solve (both substitutions) | dot products, strided backward pass | axpy forward, contiguous backward | 36-50 -> 24-26 us | - |

Tried and not shipped (same bits, asserted in `kernel-variants.rs`):

| variant | Cholesky | diagonal | note |
| --- | --- | --- | --- |
| one step per pass (`chol_row`, `invd_new`) | 352-360 us | 311-489 us | vectorised by the compiler, but the passes are short (85 entries on average) and their set-up and scalar tails cost more than the vector saves |
| 2 / 4 / 6 / 8 / 12 / 16 steps per pass, generic (`chol_kn`, `invdiag_kn`) | 271-277 / 252-264 / 265-274 / 281-290 / 345-464 / 499-559 us | 263-286 / 233-247 / 244-254 / 280-294 / 331-422 / 339-428 us | four is the fastest, written out a little faster than generic |
| blocks of 2-16 rows, one step per pass (`chol_blk`) | 341-365 us | - | no gain over one row |
| blocks of 1-8 rows x 4 steps through helper functions (`chol_rk4`, two forms of its pass) | 201-764 us, erratic | - | at 1 row it is the shipped algorithm and measured 348-763 us: the compiler's code for the pass depends on how it is written |
| pairs of rows sharing the column loads (`chol_pair`), pairs of right-hand sides (`invdiag_pair`) | 289-291 us | 178-249 us | Cholesky slower; the diagonal between -20 % and +11 % in two runs, not separable from the noise here |
| fixed-width chunks on local copies, zipped iterators, stack copies (`chol_v`, `invdiag_v`) | 308-662 us | 218-761 us | attempts to make the compiler vectorise the four-step pass; all slower |

The shipped four-step pass is scalar, at about two cycles per entry: in
the assembly of the standalone program (`kernel-variants.rs`, `chol_k4`,
x86-64-v3) only the one-step tail has vector instructions. The core's own
build was not disassembled; its timings of the same kernels (the ignored
test) agree with the standalone ones. Explicit SIMD for that pass (AVX2 with a
run-time check, as `gemclean/kernels.rs`; no fused multiply-add, so the
bits stay) is the next step for the factorisation and the diagonal: see
the coordinator's section.

### Whole solve, one thread (ignored test `timings_of_the_kernels`)

64 antennas, weights 1, no flags, best of 3, ms per channel, under the
shared lock beside other sessions (indicative; the reference arm itself
ranged as shown):

| dumps x channels | reference | items 1-3, 5, 7 | + prefetch (8 rows) | + item 4 (shipped) |
| --- | --- | --- | --- | --- |
| 1 x 64 | 2.2-2.6 | 0.67 | 0.65 | 0.56 |
| 4 x 16 | 3.0-3.4 | 1.19 | 1.13 | 0.72 |
| 16 x 4 | 4.0-5.9 | 2.57 | 2.50 | 1.38 |
| 16 x 64 | 8.4-9.6 | 5.96 | 3.67 | 2.13 |

Prefetch distances of 4, 8, 16 and 32 rows gave 3.05, 3.67, 3.16 and 4.52
ms at 16 x 64, within this host's noise of each other except 32; 8 is
`wgridder`'s. After the change a row costs about 27 ns of accumulation
when its cells are near each other (16 x 4) and about 50 ns when they are
64 channels apart.

## Proposal, not built: per-baseline sums for intervals of many dumps

*Proposed only. Nothing below is implemented or measured.*

**What.** Within an interval, for each channel, baseline and hand, sum
over the dumps into a block of local numbers (the ten products
`w c_i c_j` of each equation pair, the four `w c_i y` pairs, `w y^2`) and
add each baseline's block to the normal equations once. The matrix then
takes one scatter per baseline instead of one per row.

**What it can and cannot save.** The model `M` is the sky model corrupted
by the higher terms and P, so it differs from dump to dump and the
products per row are still computed; only the adds into the 258 KB
triangle become adds into a block in L1. After this branch a row costs
about 27 ns when its cells are in cache, most of it those products, so I
expect well under 2x on the accumulation, not the factor "number of
dumps" of the audit. That factor needs the model to be the same in every
dump of a baseline (then `sum w` and `sum w y` are enough), which holds
for an unpolarised calibrator only when no time-variable term is applied
to the model. `calibrate.average_time` (task E2, CASA's estimator)
already gives one row per baseline and interval, with results that differ
by design; this proposal is the exact least-squares sum in another order.

**Why it is not bit-identical.** An entry such as `(4p, 4p)` now receives
`sum over baselines of (sum over dumps)` where it received every row's
addend in row order: the same real number, another rounding.

**Rule to freeze before any code** (a speed-up that moves results within
a written tolerance: ordinary checks, no full-size run).

- Tolerance against this branch's solve, per element: `d` within
  `1e-12 * max(|d|, sqrt(var_re + var_im))` (a leakage near zero is
  judged on the scale of its error); `var_re`, `var_im` and `chi2` within
  1e-12 relative, exact zeros kept; flags, `neq`, `npar` and the gauge
  antenna equal. The matrix entries would move by a few ulp and the solve
  amplifies that by the condition number, which is not measured here; if
  1e-12 fails on a well-conditioned case the proposal is wrong, not the
  tolerance. A miss is a miss.
- Cases: the unit cases of
  `solve_keeps_every_bit_of_the_reference_solve` with the tolerance in
  place of equality, the bench at 4 x 1,024 and 16 x 256, and a
  near-singular case (a polarised calibrator with little parallactic
  coverage), where the amplification is largest and the tolerance is most
  likely to fail.
- One dump per interval must stay bit-identical (a baseline's block is
  then one row: add it entry by entry in the present order, or skip the
  path).
- CASA comparison: C6's Df rows rerun with the new path
  (`research/c6-polterms.md`: gauge-free median `|delta| <= 1e-3`, p95
  `<= 5e-3`, referenced values and flags as recorded there; the twin's
  `|delta d| <= 1e-5`, recorded 1.3e-8 and 1.4e-8). The recorded figures
  must not change at the precision they are recorded at. CASA is the
  oracle for the values; the 1e-12 above is against rang itself.
- Timing rule: this note's, on 4 x 1,024 and 16 x 256, plus one
  whole-scan Df of the dev fixtures (`tools/dev_bench.py`) with
  `average_time` off; ship only if a case is faster and none slower.
- Decide first, on a prototype of the accumulation alone, whether the
  gain reaches 20 % at 16 x 256; below that, record null and stop.

## Checks

- `cargo test --release --lib cal::leakage` (core): 9 passed, 1 ignored
  (the timing test), inside the quick check's `core-test` (453 passed).
- `python tools/check_all.py --quick` on c36f3468 under
  `heavy_lock.py run --slots 4 --mem 12`, through PowerShell: **PASS in
  1,859 s** (lock wait excluded; cold test build; Linux leg 90 s, 167
  passed): pytest 2,726 passed / 174 skipped / 1 xfailed, clippy clean on
  Windows and Linux, gain-hash gate PASS, output-hash gate PASS, no
  reference changed (neither gate holds a Df solve).
- The same on f008d764 (main of 2026-12-14 merged in; one conflict, the
  appended rows of `research/tool-timings.md`, both kept), 2026-12-14:
  **PASS in 1,484 s** (Linux leg 102 s): Rust 455 core tests, pytest 2,729
  passed / 174 skipped / 1 xfailed, both gates PASS, no reference changed.
- CI on 7fa29efb (the code of c36f3468 plus the note, CHANGELOG and
  timings): `tests` (Linux and Windows) and `docs` green.
- Full local check (oracles: CASA, QuartiCal, WSClean): not run by this
  session; left to the coordinator's merge check. C6's CASA comparison of
  Df is in that check's archives; with every output bit-identical it
  cannot move.

## For the coordinator

- Ready to merge on the quick check and CI. Close #509's first two parts
  (factorisation, accumulation) with the exclusive table; the per-baseline
  part stays open as the proposal above, for the owner to take or drop.
- Nothing in `core/src/cal/apply.rs`, `python/rang/cal_*`,
  `core/src/gemclean*`, `AGENTS.md` or `tools/scorecard.py` was touched.
  `leakage.rs` now uses `crate::wgridder::prefetch` (read only).
- No output changes anywhere: Df tables, errors and SNRs keep every bit,
  so no archived hash can move.
- Candidate issues (not filed):
  1. `kind: speed`, `area: calibration`: explicit SIMD for the four-step
     pass of `cholesky` and `inverse_diagonal` (AVX2 behind a run-time
     check, SSE2 otherwise, no FMA so the bits stay). The pass is scalar
     now, about 2 cycles per entry; the gain is not measured. The solve
     still takes 0.13 ms per channel at 4 threads, most of a one-dump Df.
  2. `kind: speed`, `area: calibration`: gather a tile of channels into
     compact per-channel buffers before accumulating (bit-identical);
     worth a prototype only for many dumps and thousands of channels.
  3. The per-baseline proposal above (not bit-identical; needs the owner's
     word on the tolerance).
  4. The same row-axpy Cholesky for the other small dense solves in
     `core/src/cal/` if any still uses the dot-product form (not looked
     at here).
- Scratch `~/Build/tmp/20261212-df-chol-509` (frozen extensions, npz
  outputs) is removed at the end of the session; the worktree
  `~/Worktrees/rang/df-chol-509` stays until the merge.
