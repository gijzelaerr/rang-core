# Parallel Sd solve inside a solution interval (sd-parallel)

2026-12-07, measured. Engineering change (AGENTS.md, Claims): a speed-up that must not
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

## 3. Results (2026-12-07, nash)

Builds: main `b5577f32` and the branch `10e19ba3`, each `uv pip install` of
its worktree into its own venv (Python 3.12, public PyPI;
`results/sd-parallel/build.sh`, 840 s for both in a shared 8-slot hold).
Receipts in [results/sd-parallel/runs/](results/sd-parallel/runs/).

### 3.1 Identity

| Check | Arms | Compared | Result |
| --- | --- | --- | --- |
| unit tests | parallel against main's verbatim serial `accumulate`, `delay_errors`; whole `Solution` | 1, 2, 4, 8 threads | bit-identical |
| gain-hash gate | branch | `check_all --quick` (glacier) | ok (`slice_original`, `fixture_D`, `luno_iterations`) |
| `dev-smoke` (calibrate's K) | main j8 / branch j8 | 657 file hashes | equal but 5 JSON reports |
| `dev-cal` (K on 8 calibrator scans) | main j8 / branch j8 | 300 file hashes | `differences: []` |
| `dev-smoke-sky` + Sd (`solint 120`, `average_time: false`; 27 iterations) | main j8 / branch j8 | 658 file hashes | equal but 5 JSON reports |
| same | main j8 / branch **j2** | 658 file hashes | equal but the same 5 JSON reports |
| #65's cut, arm R, one round | main / branch, 16 threads | 82 selfcal files (Sd gain store, round-1 and final images), 65 files of the MS copy after apply (CORRECTED_DATA included) | all SHA-256 equal |

The 5 JSON reports (`image/summary.json`, three `image-report.json`,
`selfcal/summary.json`) differ only in what names the run: venv and output
paths, the GeMClean binary's SHA-256, timers, cache byte counts, flag-version
and finish time stamps (read with `diff`; a second main run of `dev-smoke-sky`, the refused arm
below, differed from the first in `image-report.json` in the same way).
Iterations, converged fractions and every hashed table, MS column and FITS
file are equal. A first try of the Sd arm was refused by the configuration
check (`selfcal.average_time: true` is dev-smoke-sky's setting and Sd solves
every sample); the arms were rerun with `average_time: false`, and the refused
runs are not used.

### 3.2 Timing (a cut timing, tier 2)

#65's cut (439,425 rows, 1,024 channels, 63 antennas, 2 time bins of 120
integrations), arm R's settings with one round (`cut-1round.yaml`), 16
threads pinned to cores 20-35, nice 19, ionice -c3, each arm in its own
shared 16-slot hold, main first (03:23-05:07 SAST), branch second
(05:09-06:16). nash was shared: load averages 10.7-17.3 (main) and
11.9-19.1 (branch), this task's own `dev-smoke` arms (8 slots) included.
One run per arm: indicative, not a tier-1 timing.

| Step | main (s) | branch (s) | branch / main |
| --- | ---: | ---: | ---: |
| Sd solve (`rounds[0].solve.wall_seconds`, includes the 126-129 s predict) | 4,429 | 1,015 | 0.23 |
| round-1 image | 463 | 361 | |
| apply | 339 | 337 | |
| final image | 379 | 372 | |
| whole selfcal (`/usr/bin/time`) | 5,632 | 2,106 | 0.37 |
| CPU use of the whole process | 212 % | 658 % | |
| peak RSS | 42.95 GB | 42.96 GB | 1.00 |

Same iterations (37) and converged fraction (0.99376) in both. #65's two Sd
solves on the same cut and settings took 4,033 and 4,124 s, so main's 4,429 s
here is within the shared host's spread. On `dev-smoke-sky` + Sd (8 threads,
single runs) the selfcal stage went from 319 to 192 s; dev-smoke's and
dev-cal's calibrate stages (K is one of many terms) moved by under 5 %
(234 / 225 s, 1,674 / 1,625 s), inside run-to-run spread.

What remains in the 1,015 s is not split by a timer: the 129 s predict, the
Python side of the solve (reading the rows, the time sort and copies in
`cal_delay._solve_field`, the gain store) and the kernel itself (63 antenna
tasks of unequal size per interval, each cell's residual computed twice). The
whole process averaged 6.6 of 16 cores. Not chased here.

### 3.3 What this changes for #65

At the measured 1,015 s per solve, rang's two-round R arm would be about
9,844 - 2 × (4,078 - 1,015) ≈ 3,700 s against O\*'s 2,712 s (an estimate from
#65's round-1 walls, not a measurement): still slower than CARACal's sequence
on this cut, now about 1.4x rather than 3.6x. The tier-1 repeat of #65 is a
separate decision.

### 3.4 Single-thread cost

With one thread in the pool `accumulate` takes the serial loop, so `-j 1`
runs main's arithmetic and cost. With two or more threads every residual is
computed twice (once per side); the cut's 4.4x at 16 threads is net of that.
