# Calibrate terms limited to per-interval parallelism (k-parallel)

2026-12-07, in progress. Engineering change (AGENTS.md, Claims): a speed-up
that must not change results. No scientific claim; byte-identity is the
validation. Follows [sd-parallel.md](sd-parallel.md), which made
`core/src/cal/delay_offset.rs` parallel over antennas inside a solution
interval and left `core/src/cal/delay.rs` (the plain K) parallel over
intervals only.

## 1. Where each calibrate term's kernel parallelises (read from the code, before any measurement)

| Term | Kernel | Parallel over |
| --- | --- | --- |
| K (calibrate's default, `kind: delay_and_offset`), selfcal Sd | `delay_offset.rs` | intervals, and antennas within an interval (sd-parallel) |
| K with `kind: "delay"` | `delay.rs` | intervals only (`solve_traced`, `delay_errors`); the FFT `initial_estimate` serial |
| G, Gsec, Gpol, B, F (gain solves) | `diag.rs` | intervals, and antennas within an interval from 2^16 cells (`PARALLEL_CELLS`, research/run-speed.md) |
| KCROSS, Xf | `crosshand.rs` | intervals only (one pass over the data) |
| Df | `leakage.rs` | (time bin, channel) jobs |

**`delay.rs` is not on the calibrate stage's path.** `rang-core calibrate`
builds its K terms in `core_pipeline.chain_terms` without a `kind` key, and
`cal_chain.run` then calls `cal_delay.gaincal(kind="delay_and_offset")`; the
configuration schema has no `kind` for a K term (`ALLOWED_TERM_KEYS`). The
plain K kernel is reached only through the Python API
(`rang.cal_delay.gaincal(..., kind="delay")`, `rang.cal_chain.primary(...,
k_kind="delay")`) and `tests/test_cal_delay.py`. Expected therefore, written
before any run: making `delay.rs` parallel inside an interval leaves every
dev-fixture hash and the calibrate stage wall of `dev-cal` and `dev-smoke`
unchanged (a null by construction, not a check of the change). Its identity
and its speed are measured by an added arm that calls
`cal_delay.gaincal(kind="delay")` directly (section 3).

## 2. Profile of the calibrate stage on main (to be filled)

Method: `research/results/k-parallel/profile.sh` runs `tools/dev_bench.py`
on nash for main (`26f1d0fb`) under `profile_terms.py`, which samples the
process tree's CPU seconds every 0.5 s and time-stamps each table as the
chain writes it under `run/calibrate/`, so each term's wall and mean cores
are read from the segment that ends with its table; with `SPY=1`, py-spy
(20 Hz, idle frames kept) splits each term's time between the Rust kernel
call and the Python around it (reading, averaging, pre-applying, writing).
`dev-cal` (calibrate only) and `dev-smoke` (`--stages flag calibrate`), 8
threads, shared 8-slot holds.

## 3. Plan

1. `delay.rs`: the sd-parallel pattern. `accumulate` one rayon task per
   antenna over that antenna's rows in `cells` order (both sides of an
   autocorrelation in one entry, the `p` side first), the serial loop kept
   for one thread; `delay_errors` per-cell, per-hand terms in parallel
   chunks, then main's sums in main's order, with main's expressions
   (`w * x * x * v.norm2()`) unchanged. `initial_estimate`, `mid_frequency`
   and `Settings` untouched (`delay_offset.rs` imports them). Unit tests:
   main's `accumulate` and `delay_errors` verbatim in the tests, the parallel
   paths against them bit for bit at 1, 2, 4 and 8 threads, and whole
   `Solution`s at 1, 2, 4 and 8 threads.
2. Any other term section 2 shows on few cores in its kernel: the same
   pattern, the same kind of tests.
3. Measure: `dev-cal` and `dev-smoke` main against branch,
   `differences: []` and the calibrate stage wall (a cut timing, two runs per
   arm); and the added `kind="delay"` arm on `dev-cal`'s MS: solutions
   bit-identical, kernel wall main against branch.
