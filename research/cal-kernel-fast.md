# Calibration kernels on the parallel hands (cal-kernel-fast, #414)

2026-12-09. Engineering change (AGENTS.md, Claims): a speed-up that must not
change results, checked by byte-identity, timed on cuts. No scientific claim.
Issue #414 (from Antigravity's review, `outputs/agent-mail/from-antigravity.md`
idea 6) proposed (1) dropping the 2x2 arithmetic with the literal zeros and
ones of `diag(g)` and `IDENTITY` in `delay_offset.rs`, `diag.rs` and
`diag_dd.rs`, bit-identical, and (2) a segmented phasor recurrence and SIMD,
within 1e-12 of the gains. The brief: measure first; step 2 only if step 1
leaves the solve a large share of its stage.

## 1. Where the solve time is (measured before any code change)

Main `69780a98`, nash, venv `venv-base`, every job a shared heavy_lock hold
(nice 19, ionice -c3) on a host shared with other agents' jobs; single runs.
Run root `nash:~/rang-data/outputs/20261209-cal-kernel-fast`, scripts
[`results/cal-kernel-fast/measure.sh`](results/cal-kernel-fast/measure.sh)
and [`profile.py`](results/cal-kernel-fast/profile.py) (selfcal-fastest's
timers plus the kept-state kernel entry points).

Results: section 4.

## 2. Step 1: parallel-hand kernels (implemented)

Only correlations 0 and 3 of the data, weights, model, residual and
operators reach the sums: QuartiCal's `delay_and_offset`, `diag_complex` and
`phase` kernels zero the cross-hand residual before `J^H r`. The 2x2 sweep
still computed all four correlations of `rop_pq = diag(g_q) M^H`,
`v_pq = (I^H diag(g_p)) rop_pq^H`, the residual (with a square root and a
division per correlation for `phase` and `delay_and_offset`), `rop_qp` and the
`I rop`, `1/|.|^2` and `I (res rop)` products of `elem`.

`cell_terms_par` (`delay_offset.rs`) and `par_cell`, `par_elem_complex`,
`par_elem_phase` (`diag.rs`) compute per hand `rop_pq = g_q conj(M)`,
`v_pq = g_p conj(rop_pq)`, `rop_qp = g_p M` and the residual and `elem`
terms by the same operations in the same order, with the products by a
literal 0 and 1 removed (no contraction, no reassociation). The sums are
added in the unchanged order of each path (serial, blocked, per antenna).

Why the bits are the same, and when the 2x2 kernels still run:

- `1 * x` is `x` exactly, and `x + 0 * y` is `x` for finite `y` up to the
  sign of a zero. A zero's sign never reaches a sum: every `jhj` and `jhr`
  starts at `+0`, and `+0 + -0` is `+0`. The only divisions are by squared
  magnitudes (`1/|v|^2`, `|v|^2/|d|^2`), which have no sign.
- `0 * y` is NaN when `y` is not finite. The 2x2 kernels let a non-finite
  cross-hand model value, a non-finite gain of the other hand, or an
  overflowing cross-hand product spread into the kept hand that way. So the
  parallel-hand kernels run only when every data, weight and model value is
  finite (a scalar model within `f32`'s range; one parallel scan per solve,
  `inputs_bounded`) and every gain of the interval has
  `1e-20 <= |g|^2 <= 1e20` (checked per accumulation, `gain_bounded`; the
  `delay_and_offset` and `phase` gains are `exp(i phi)`). Under these bounds
  every dropped cross-hand product stays below about 1e260 and every dropped
  `1/|g m|^2` is finite. Otherwise the unchanged 2x2 code runs, NaNs
  included. Python's `finite_cells` already zeroes and flags non-finite
  cells before any solve, so the fall-back is for direct callers.

Not changed: `diag_dd.rs` (the direction-dependent term runs only in the DD
oracle tools, `tools/oracles/dd*`, never in a pipeline stage, so no fixture
or gate would time or exercise a change; left for when DD solves enter a
stage), `diag_stream.rs` (keeps the 2x2 `accumulate_cells`), `delay.rs` and
the error terms (already per hand).

Identity evidence (criterion written before measuring: byte-identity; any
difference is a bug):

- Unit tests against main's verbatim 2x2 arithmetic
  (`accumulate_main` in `delay_offset.rs`, `accumulate_cells` in `diag.rs`,
  both unchanged), bit for bit in every `jhj` and `jhr`:
  `parallel_hand_kernels_are_the_two_by_two_ones` in both modules (stored and
  scalar models; exact and negative zeros, `f32` subnormals and -3e37 in
  every correlation; zero cross-hand models; autocorrelation cells; unit and
  random-amplitude gains, `exp(+-4)`; both `diag` kinds; serial, blocked and
  per-antenna paths, 1-8 threads) and
  `unbounded_values_take_the_two_by_two_kernels` (NaN, infinite, 1e11 and
  1e-11 gains, a NaN cross-hand model, a 1e39 scalar model: the 2x2 kernels
  run and give main's sums, NaNs included). The existing
  `parallel_accumulate_is_main_bit_for_bit` now runs the parallel-hand path
  against `accumulate_main`.
- Gain-hash gate, output-hash gate (215 hashes, A1 small, flag to one
  selfcal round) and dev_bench `--expect` on dev-smoke and dev-cal: section 4.

## 3. Kernel micro-timing (a cut timing)

`time_parallel_hands` (`delay_offset.rs`, `#[ignore]`): one interval of 64
antennas (2,016 baselines) and 256 channels, 516,096 cells, unit-modulus
gains; seconds per accumulation, glacier (Windows, release build) in a shared
8-slot hold, warm, 20 (serial) and 50 (8 threads) repetitions:

| Path | 2x2 | parallel hands | |
| --- | ---: | ---: | ---: |
| serial (`accumulate_serial`) | 0.0232 | 0.0210 | 0.91x |
| 8 threads (`accumulate_blocked`) | 0.0059 | 0.0049 | 0.83x |

A first, unwarmed run with 5 and 20 repetitions gave 0.0242 -> 0.0255 and
0.0113 -> 0.0061 s: the spread of a shared host is as large as the effect.
The gain is 10-20 %, not the 2.5-4x estimated in #414: LLVM already folds
`1 * x` (exact), so the remaining work per cell is the parallel hands' own
divisions and square roots, the loads, and the per-antenna summation of
the terms, which this change does not touch.

## 4. Measurements

Pending (base and branch arms queued on nash).

## 5. Step 2 (segmented phasor recurrence, SIMD)

Pending the measurements of section 4.
