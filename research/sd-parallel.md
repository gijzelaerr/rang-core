# Parallel Sd solve inside a solution interval (sd-parallel)

2026-12-07. Engineering change (AGENTS.md, Claims): a speed-up that must not
change results. No scientific claim. Follows #65's result section
([selfcal-caracal-65.md](selfcal-caracal-65.md), "Where the time goes"): rang's
selfcal spent 83 % of its wall in the two Sd solves (4,033 and 4,124 s on the
dev-img-3k cut) on 1-1.5 of 16 cores, because `core/src/cal/delay_offset.rs`
ran in parallel over solution intervals only, and CARACal's 120-integration
solint gives 2 intervals on that cut.

## 1. Change

`delay_offset.rs` (QuartiCal 0.2.7's `delay_and_offset`; used by selfcal's Sd
and by calibrate's K, whose default kind is `delay_and_offset`):

- **`accumulate`** (the `jhj`, `jhr` sums of every antenna, once per iteration,
  all the time of the solve): one rayon task per antenna instead of one serial
  loop over the interval's cells. The interval keeps, per antenna, the ranges
  of `cells` of its rows in `cells` order (`ant_rows`); a task walks those
  ranges and adds its side of each cell. Every antenna therefore sums exactly
  the terms of main's serial loop in exactly its order, so the sums are
  bit-identical at any thread count. The residual of a cell is computed once
  per side, so twice per cell (the cost of the per-antenna split). A row with
  `p == q` is listed once, with both sides, so the `p` then `q` order per cell
  is kept. With one thread in the pool the serial loop runs (same bits, no
  doubled residuals).
- **`delay_errors`** (once per solve): the per-cell, per-hand terms
  `(w |scaled - v|^2, w |v|^2)` in parallel over fixed chunks of 2^14 cells,
  then main's sums over them in main's order, serially, in groups of 2^20
  cells. Bit-identical by construction.
- Unchanged: the per-interval parallelism, the conjugate-gradient update, the
  gain and flag ladder updates, the stop rule, `intervals` (beyond recording
  `ant_rows`), the initial estimates.

## 2. What counts (written before any measurement)

- **Criterion: byte-identity.** The parallel sums reproduce main's order
  exactly, so the delays, offsets, gains, flags, iterations, stop fraction and
  errors must be bit-identical to main, at every thread count. Any difference
  is a bug, not a tolerance question; no tolerance is used.
- Checks:
  1. unit tests (`cal::delay_offset::tests`): main's `accumulate` and
     `delay_errors` kept verbatim in the tests as the serial reference; the
     parallel `accumulate` and `delay_errors` against them bit for bit at 1, 2,
     4 and 8 threads on a sim with 13 antennas (one dead), 3 time bins, 2
     frequency bins, unflagged autocorrelations, 10 % flagged cells and zero
     weights; whole `Solution`s (delays, offsets, gains, both flag sets,
     iterations, fraction) equal at 1, 2, 4 and 8 threads with and without the
     offset start and the FFT estimate;
  2. the gain-hash gate (`tools/check_all.py --quick`);
  3. dev fixtures on nash, main against branch, `differences: []` from
     `tools/dev_bench.py --expect`: `dev-smoke` (calibrate's K), `dev-cal`
     (K on every calibrator), and an Sd-heavy case, `dev-smoke-sky` with
     `selfcal.terms: [{type: Sd, solint: 120}]`; for that case also the branch
     at `--threads 2` against main at 8 (results independent of `-j`);
  4. #65's cut (arm R's settings, `rang-cut.yaml`, with **one round instead of
     two**, a deviation to halve the main arm's ~2.7 h): main against branch,
     the selfcal stage's gain store and final images by SHA-256.
- **Timing:** Sd stage wall (`summary.json`'s `wall_seconds` of the solve
  step) and the whole selfcal wall, main against branch, on the cut, 16
  threads pinned to cores 20-35 as #65, labelled as a cut timing with the
  hold (shared or exclusive) and the neighbour load.

## 3. Results

(pending)
